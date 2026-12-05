'use client';

import { useState, useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { format } from 'date-fns';
import { History, Plus, RotateCcw, Loader2, User } from 'lucide-react';
import { useBillingStore } from '@/store/billingStore';
import { useShallow } from 'zustand/react/shallow';
import { useAuthStore } from '@/store/authStore';
import { salesApi, productsApi } from '@/lib/apiClient';
import { quickAddLine } from '@/lib/cartLine';
import { useToast } from '@/hooks/use-toast';

interface HistoryItem {
    id: string;
    productId?: string | null;
    batchId?: string | null;
    batchNo?: string | null;
    productName: string;
    qtyStrips: number;
    qtyLoose: number;
    packSize?: number;
    packUnit?: string;
    scheduleType?: string;
    rate: number;
    totalAmount: number;
}

interface HistoryInvoice {
    id: string;
    invoiceNo: string;
    invoiceDate: string;
    patientId?: string | null;
    patientMemberName?: string | null;
    doctorName?: string | null;
    grandTotal: number;
    isReturn?: boolean;
    isCancelled?: boolean;
    items?: HistoryItem[];
}

export function CustomerHistoryRail() {
    const { drafts, activeDraftId, addToCart } = useBillingStore(
        useShallow((s) => ({
            drafts: s.drafts,
            activeDraftId: s.activeDraftId,
            addToCart: s.addToCart,
        })),
    );
    const { outlet } = useAuthStore();
    const { toast } = useToast();

    const draft = activeDraftId ? drafts[activeDraftId] : null;
    const customer = draft?.customer || null;
    const patient = draft?.patient || null;
    const ledger = draft?.customerLedger || null;
    const saleType = draft?.saleType || 'RETAIL';
    const outletId = outlet?.id || '';

    const [addingKey, setAddingKey] = useState<string | null>(null);

    const customerId = customer?.id || '';
    const partySearchName = !customerId && ledger?.name ? ledger.name : '';

    const { data, isLoading } = useQuery({
        queryKey: ['customer-order-history', outletId, customerId, partySearchName],
        queryFn: async () => {
            if (!outletId || (!customerId && !partySearchName)) return { data: [] as HistoryInvoice[] };
            const res = await salesApi.list(outletId, {
                ...(customerId ? { customerId } : { search: partySearchName }),
                includeItems: true,
                pageSize: 15,
            });
            const list = ((res as any)?.data || []) as HistoryInvoice[];
            const saleBills = list.filter(
                (inv) => !inv.isReturn && !inv.isCancelled && inv.invoiceNo !== 'OPENING-BAL' && (inv as any).paymentMode !== 'receipt',
            );
            // For ledger-fallback / Marg-imported bills that don't include inline items, fetch via salesApi.getItems (same as Customer Detail page)
            const enriched = await Promise.all(
                saleBills.map(async (inv) => {
                    if (inv.items && inv.items.length > 0) return inv;
                    try {
                        const itemsRes = await salesApi.getItems(inv.id);
                        return { ...inv, items: (itemsRes?.data || []) as HistoryItem[] };
                    } catch {
                        return inv;
                    }
                }),
            );
            return { ...res, data: enriched };
        },
        enabled: !!outletId && (!!customerId || !!partySearchName),
        staleTime: 30_000,
    });

    const pastBills = useMemo(() => {
        const list = ((data as any)?.data || []) as HistoryInvoice[];
        if (!patient?.id || !customer?.id) return list;
        // When a specific family member ("Billing For") is selected, show that person's bills;
        // for the primary account holder, include bills with matching patientId or unset patientId.
        if (patient.id === customer.id) {
            return list.filter((inv) => !inv.patientId || inv.patientId === customer.id);
        }
        return list.filter((inv) => inv.patientId === patient.id);
    }, [data, patient?.id, customer?.id]);

    type AddOutcome =
        | { ok: true; productName: string; batchNo: string; switchedFrom?: string | null; qtyAdjustedNote?: string }
        | { ok: false; productName: string; reason: string };

    const addHistoryItemToCart = async (item: {
        productId?: string | null;
        batchId?: string | null;
        batchNo?: string | null;
        productName: string;
        qtyStrips: number;
        qtyLoose: number;
    }): Promise<AddOutcome> => {
        if (!outletId || !activeDraftId) {
            return { ok: false, productName: item.productName, reason: 'No active bill selected' };
        }
        const results = await productsApi.search(item.productName, outletId, 'billing');
        const product =
            results.find((p) => (item.productId && p.id === item.productId) || p.name.toUpperCase() === item.productName.toUpperCase()) ||
            results[0];

        if (!product) {
            return { ok: false, productName: item.productName, reason: 'Product not found in catalogue' };
        }

        const batches = product.batches || [];
        const hasStock = (b: (typeof batches)[number]) => (b.qtyStrips || 0) > 0 || (b.qtyLoose || 0) > 0;
        const isNotExpired = (b: (typeof batches)[number]) => {
            if (!b.expiryDate) return true;
            const d = new Date(b.expiryDate);
            return Number.isNaN(d.getTime()) || d >= new Date(new Date().toDateString());
        };

        // 1. Try the exact same batch from history first
        const sameBatch = batches.find(
            (b) =>
                (item.batchId && b.id === item.batchId) ||
                (item.batchNo && b.batchNo?.toUpperCase() === item.batchNo.toUpperCase()),
        );

        let pickedBatch = sameBatch && hasStock(sameBatch) && isNotExpired(sameBatch) ? sameBatch : undefined;
        let switchedFrom: string | null = null;

        // 2. If same batch is unavailable/expired/out of stock, pick another in-stock non-expired batch (FEFO order)
        if (!pickedBatch) {
            pickedBatch = batches.find((b) => hasStock(b) && isNotExpired(b)) || batches.find((b) => hasStock(b));
            if (pickedBatch && (item.batchNo || item.batchId)) {
                switchedFrom = item.batchNo || sameBatch?.batchNo || 'previous batch';
            }
        }

        if (!pickedBatch) {
            const batchNote = item.batchNo
                ? `Batch ${item.batchNo} is out of stock and no other batch is available`
                : 'No stock available in any batch';
            return { ok: false, productName: product.name, reason: batchNote };
        }

        const wantStrips = item.qtyStrips > 0 ? item.qtyStrips : item.qtyLoose > 0 ? 0 : 1;
        const wantLoose = item.qtyLoose > 0 ? item.qtyLoose : 0;

        const built = quickAddLine({
            product,
            batch: pickedBatch,
            qtyStrips: String(wantStrips),
            qtyLoose: String(wantLoose),
            discountPct: '0',
            saleType,
        });

        if (!built.ok) {
            const availStrips = Math.max(0, pickedBatch.qtyStrips || 0);
            const availLoose = Math.max(0, pickedBatch.qtyLoose || 0);
            const fallback = quickAddLine({
                product,
                batch: pickedBatch,
                qtyStrips: String(availStrips > 0 ? Math.min(wantStrips || 1, availStrips) : 0),
                qtyLoose: String(availStrips > 0 ? 0 : Math.min(wantLoose || 1, availLoose)),
                discountPct: '0',
                saleType,
            });
            if (!fallback.ok) {
                return {
                    ok: false,
                    productName: product.name,
                    reason: 'message' in built ? built.message : 'Unable to add item',
                };
            }
            addToCart(activeDraftId, fallback.item);
            return {
                ok: true,
                productName: product.name,
                batchNo: pickedBatch.batchNo,
                switchedFrom,
                qtyAdjustedNote: `added available qty (previous qty exceeded stock)`,
            };
        }

        addToCart(activeDraftId, built.item);
        return {
            ok: true,
            productName: product.name,
            batchNo: pickedBatch.batchNo,
            switchedFrom,
        };
    };

    const handleAddSingle = async (
        key: string,
        item: { productId?: string | null; batchId?: string | null; batchNo?: string | null; productName: string; qtyStrips: number; qtyLoose: number },
    ) => {
        setAddingKey(key);
        try {
            const res = await addHistoryItemToCart(item);
            if (!res.ok) {
                toast({
                    variant: 'destructive',
                    title: `Cannot add ${res.productName}`,
                    description: res.reason,
                });
                return;
            }
            const notes = [
                res.switchedFrom ? `${res.switchedFrom} unavailable → picked Batch ${res.batchNo}` : null,
                res.qtyAdjustedNote || null,
            ].filter(Boolean);
            toast({
                title: `Added ${res.productName}`,
                description: notes.length ? notes.join(' · ') : undefined,
            });
        } finally {
            setAddingKey(null);
        }
    };

    const handleRepeatBill = async (inv: HistoryInvoice) => {
        const items = inv.items || [];
        if (items.length === 0) return;
        setAddingKey(inv.id);
        let addedCount = 0;
        const switched: string[] = [];
        const skipped: string[] = [];
        try {
            for (const it of items) {
                const res = await addHistoryItemToCart(it);
                if (res.ok) {
                    addedCount += 1;
                    if (res.switchedFrom) switched.push(`${res.productName} → ${res.batchNo}`);
                } else {
                    skipped.push(`${res.productName}: ${res.reason}`);
                }
            }
            if (skipped.length > 0) {
                toast({
                    variant: 'destructive',
                    title: addedCount > 0 ? `Added ${addedCount}/${items.length} items (${skipped.length} skipped)` : `Could not repeat ${inv.invoiceNo}`,
                    description: skipped.join(' | '),
                });
            } else if (addedCount > 0) {
                toast({
                    title: `Repeated ${addedCount} of ${items.length} item(s) from ${inv.invoiceNo}`,
                    description: switched.length ? `Switched batch: ${switched.join(', ')}` : undefined,
                });
            }
        } finally {
            setAddingKey(null);
        }
    };

    const formatShortDate = (iso: string) => {
        try {
            return format(new Date(iso), 'dd MMM yyyy');
        } catch {
            return iso;
        }
    };

    const qtyTag = (s: number, l: number) => {
        if (s > 0 && l > 0) return `${s}S ${l}L`;
        if (s > 0) return `${s}S`;
        if (l > 0) return `${l}L`;
        return '1S';
    };

    const hasParty = !!(customer?.id || ledger?.id || ledger?.name);

    if (!hasParty) {
        return (
            <div className="hidden lg:flex flex-col h-full bg-white border-l border-slate-200 p-6 items-center justify-center text-center">
                <div className="w-10 h-10 rounded-full bg-slate-100 flex items-center justify-center text-slate-400 mb-3">
                    <User className="w-5 h-5" />
                </div>
                <p className="text-sm font-semibold text-slate-700">Last Billing &amp; Items</p>
                <p className="text-xs text-slate-500 mt-1 max-w-[240px]">
                    Select a customer or party to see their past bills and add previous items in 1 click.
                </p>
            </div>
        );
    }

    const lastVisit = pastBills[0]?.invoiceDate ? formatShortDate(pastBills[0].invoiceDate) : null;
    const viewingPerson = patient?.name && customer?.id && patient.id !== customer.id ? patient.name : null;

    return (
        <aside className="hidden lg:flex flex-col h-full bg-slate-100 border-l border-slate-300 overflow-hidden" aria-label="Order History">
            {/* High-Contrast Dark Header */}
            <div className="px-4 py-3 bg-slate-900 text-white border-b border-slate-800 shrink-0 flex items-center justify-between gap-2">
                <div className="flex items-center gap-2 min-w-0">
                    <History className="w-4 h-4 text-sky-400 shrink-0" />
                    <h3 className="text-sm font-bold tracking-tight">Past Bills</h3>
                    <span className="text-xs font-semibold text-slate-300">({pastBills.length})</span>
                    {viewingPerson && (
                        <span className="text-[11px] font-semibold text-sky-300 bg-slate-800 border border-slate-700 rounded px-1.5 py-0.5 truncate">
                            {viewingPerson}
                        </span>
                    )}
                </div>
                {lastVisit && (
                    <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-emerald-300 bg-emerald-950/70 border border-emerald-700/60 rounded-full px-2.5 py-0.5 shrink-0">
                        <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                        Last: {lastVisit}
                    </span>
                )}
            </div>

            {/* Scrollable Past Bills & Items */}
            <div className="flex-1 min-h-0 overflow-y-auto p-3 space-y-3 bg-slate-100">
                {isLoading ? (
                    <div className="flex items-center justify-center py-10 text-xs text-slate-600 gap-2">
                        <Loader2 className="w-4 h-4 animate-spin text-blue-600" />
                        Loading past bills...
                    </div>
                ) : pastBills.length === 0 ? (
                    <div className="bg-white border border-slate-200 rounded-lg p-5 text-center shadow-sm">
                        <History className="w-5 h-5 text-slate-400 mx-auto mb-1.5" />
                        <p className="text-xs font-semibold text-slate-700">
                            {viewingPerson ? `No past bills for ${viewingPerson}` : 'No past bills found'}
                        </p>
                        <p className="text-[11px] text-slate-500 mt-0.5">
                            Previous orders and items will appear here once billed.
                        </p>
                    </div>
                ) : (
                    pastBills.map((inv, idx) => (
                        <div
                            key={inv.id}
                            className={
                                idx === 0
                                    ? 'bg-white border border-blue-300 ring-1 ring-blue-100 rounded-lg overflow-hidden shadow-sm'
                                    : 'bg-white border border-slate-200 rounded-lg overflow-hidden shadow-sm'
                            }
                        >
                            {/* Bill Header */}
                            <div
                                className={
                                    idx === 0
                                        ? 'px-3 py-2.5 bg-blue-50/80 border-b border-blue-200/80 flex items-center justify-between gap-2'
                                        : 'px-3 py-2 bg-slate-50 border-b border-slate-200 flex items-center justify-between gap-2'
                                }
                            >
                                <div className="min-w-0">
                                    <div className="flex items-center gap-1.5">
                                        <span className="text-xs font-bold text-slate-900">{inv.invoiceNo}</span>
                                        {idx === 0 && (
                                            <span className="text-[10px] font-bold uppercase tracking-wider px-1.5 py-0.5 rounded bg-blue-600 text-white">
                                                Last Bill
                                            </span>
                                        )}
                                    </div>
                                    <div className="text-[11px] text-slate-600 truncate mt-0.5">
                                        {formatShortDate(inv.invoiceDate)}
                                        {inv.patientMemberName ? ` · for ${inv.patientMemberName}` : ''}
                                        {inv.doctorName ? ` · Dr. ${inv.doctorName}` : ''}
                                    </div>
                                </div>
                                <span className="text-sm font-black text-slate-900 tabular-nums shrink-0">
                                    ₹{Number(inv.grandTotal || 0).toFixed(2)}
                                </span>
                            </div>

                            {/* Bill Items List */}
                            {inv.items && inv.items.length > 0 && (
                                <div className="divide-y divide-slate-100 bg-white">
                                    {inv.items.map((it) => {
                                        const itemKey = `${inv.id}-${it.id}`;
                                        return (
                                            <div
                                                key={it.id}
                                                className="px-3 py-2 flex items-center justify-between gap-2 hover:bg-slate-50 transition-colors"
                                            >
                                                <div className="min-w-0 flex-1">
                                                    <div className="text-xs font-semibold text-slate-800 truncate" title={it.productName}>
                                                        {it.productName}
                                                    </div>
                                                    <div className="text-[11px] text-slate-500 tabular-nums">
                                                        Qty: {qtyTag(it.qtyStrips, it.qtyLoose)} · ₹{Number(it.totalAmount || 0).toFixed(2)}
                                                    </div>
                                                </div>
                                                <button
                                                    type="button"
                                                    disabled={addingKey === itemKey}
                                                    onClick={() => handleAddSingle(itemKey, it)}
                                                    className="shrink-0 h-7 px-2.5 rounded border border-blue-200 bg-blue-50/70 hover:bg-blue-600 hover:border-blue-600 hover:text-white text-[11px] font-bold text-blue-700 flex items-center gap-1 transition-colors"
                                                >
                                                    <Plus className="w-3 h-3" />
                                                    {addingKey === itemKey ? '...' : 'Add'}
                                                </button>
                                            </div>
                                        );
                                    })}
                                </div>
                            )}

                            {/* Repeat Entire Bill */}
                            {inv.items && inv.items.length > 0 && (
                                <div className="px-3 py-2 bg-slate-50 border-t border-slate-200">
                                    <button
                                        type="button"
                                        disabled={addingKey === inv.id}
                                        onClick={() => handleRepeatBill(inv)}
                                        className={
                                            idx === 0
                                                ? 'w-full h-8 rounded-md bg-blue-600 hover:bg-blue-700 text-white text-xs font-bold flex items-center justify-center gap-1.5 transition-colors shadow-xs'
                                                : 'w-full h-7 rounded-md border border-slate-300 bg-white hover:bg-slate-100 text-xs font-bold text-slate-700 flex items-center justify-center gap-1.5 transition-colors'
                                        }
                                    >
                                        <RotateCcw className="w-3 h-3" />
                                        {addingKey === inv.id ? 'Adding items...' : 'Repeat Bill'}
                                    </button>
                                </div>
                            )}
                        </div>
                    ))
                )}
            </div>
        </aside>
    );
}
