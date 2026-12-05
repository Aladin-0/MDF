'use client';

import React, { useEffect, useState } from 'react';
import { BookOpen, Building2, Loader2 } from 'lucide-react';
import { format } from 'date-fns';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { salesApi } from '@/lib/apiClient';
import { isInterstate as isInterstateBill } from '@/lib/gstState';
import { cn } from '@/lib/utils';
import type { Customer, Ledger, Outlet } from '@/types';

interface Props {
    outletId: string;
    outlet?: Outlet | null;
    customer?: Customer | null;
    ledger?: Ledger | null;
    billTotal: number;
}

export function WholesalePartyHud({ outletId, outlet, customer, ledger, billTotal }: Props) {
    const [ledgerOpen, setLedgerOpen] = useState(false);
    const [loading, setLoading] = useState(false);
    const [bills, setBills] = useState<any[]>([]);

    const customerId = customer?.id || (ledger as any)?.linkedCustomerId;
    const partyName = customer?.name || ledger?.name || '';
    const outstanding = Number(customer?.outstanding ?? ledger?.currentBalance ?? 0);
    const interstate = isInterstateBill(outlet ?? undefined, customer ?? undefined, ledger ?? undefined);
    const gstin = customer?.gstin || (ledger as any)?.gstin || '';

    useEffect(() => {
        if (!customerId) return;
        const onKey = (e: KeyboardEvent) => {
            if (e.key === 'F5') {
                e.preventDefault();
                setLedgerOpen(true);
            }
        };
        window.addEventListener('keydown', onKey);
        return () => window.removeEventListener('keydown', onKey);
    }, [customerId]);

    useEffect(() => {
        if (!ledgerOpen || !outletId || !customerId) return;
        let cancelled = false;
        setLoading(true);
        salesApi
            .listByCustomer(outletId, customerId)
            .then((res: any) => {
                if (cancelled) return;
                const list = res?.data ?? res ?? [];
                setBills(Array.isArray(list) ? list.slice(0, 20) : []);
            })
            .catch(() => {
                if (!cancelled) setBills([]);
            })
            .finally(() => {
                if (!cancelled) setLoading(false);
            });
        return () => {
            cancelled = true;
        };
    }, [ledgerOpen, outletId, customerId]);

    if (!customerId) return null;

    return (
        <>
            <div
                data-testid="wholesale-party-hud"
                className="flex flex-wrap items-center justify-between gap-2 px-3 py-1.5 bg-slate-50 border-b border-slate-200 text-xs"
            >
                <div className="flex flex-wrap items-center gap-2">
                    <span className="inline-flex items-center gap-1 font-semibold text-slate-700">
                        <Building2 className="w-3.5 h-3.5 text-indigo-600" />
                        {partyName}
                    </span>
                    <span className="px-2 py-0.5 rounded-full border border-indigo-200 bg-indigo-50 text-indigo-700 font-semibold">
                        {interstate ? 'Inter-State · IGST' : 'Intra-State · CGST+SGST'}
                    </span>
                    {gstin && (
                        <span className="px-2 py-0.5 rounded border border-slate-200 bg-white font-mono text-[11px] text-slate-600">
                            GSTIN: {gstin}
                        </span>
                    )}
                </div>

                <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => setLedgerOpen(true)}
                    className="h-7 px-2.5 text-xs font-semibold border-slate-300 bg-white hover:bg-slate-100"
                >
                    <BookOpen className="w-3.5 h-3.5 mr-1.5 text-indigo-600" />
                    Party Ledger <kbd className="ml-1.5 text-[10px] text-slate-400 font-mono">F5</kbd>
                </Button>
            </div>

            <Dialog open={ledgerOpen} onOpenChange={setLedgerOpen}>
                <DialogContent className="max-w-2xl max-h-[85vh] flex flex-col p-0 overflow-hidden">
                    <DialogHeader className="px-5 py-3.5 border-b bg-slate-50">
                        <DialogTitle className="text-base font-bold flex items-center justify-between pr-6">
                            <span>Party Ledger — {partyName}</span>
                            <span className="text-sm font-semibold text-indigo-700">
                                Outstanding: ₹{outstanding.toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                            </span>
                        </DialogTitle>
                    </DialogHeader>
                    <div className="flex-1 overflow-y-auto p-4">
                        {loading ? (
                            <div className="flex items-center justify-center py-10 gap-2 text-sm text-slate-500">
                                <Loader2 className="w-4 h-4 animate-spin" /> Loading recent bills…
                            </div>
                        ) : bills.length === 0 ? (
                            <div className="text-center py-10 text-sm text-slate-500">No recent invoices found for this party.</div>
                        ) : (
                            <table className="w-full text-xs border-collapse">
                                <thead>
                                    <tr className="border-b bg-slate-50 text-slate-500 uppercase">
                                        <th className="text-left py-2 px-2">Invoice #</th>
                                        <th className="text-left py-2 px-2">Date</th>
                                        <th className="text-left py-2 px-2">Payment</th>
                                        <th className="text-right py-2 px-2">Amount</th>
                                    </tr>
                                </thead>
                                <tbody className="divide-y">
                                    {bills.map((b: any) => (
                                        <tr key={b.id} className="hover:bg-slate-50">
                                            <td className="py-2 px-2 font-mono font-semibold text-slate-800">{b.invoiceNo}</td>
                                            <td className="py-2 px-2 text-slate-600">
                                                {b.invoiceDate ? format(new Date(b.invoiceDate), 'dd MMM yyyy') : '—'}
                                            </td>
                                            <td className="py-2 px-2 uppercase text-slate-600">{b.paymentMode || 'credit'}</td>
                                            <td className="py-2 px-2 text-right font-bold tabular-nums">
                                                ₹{Number(b.grandTotal || 0).toLocaleString('en-IN', { minimumFractionDigits: 2 })}
                                            </td>
                                        </tr>
                                    ))}
                                </tbody>
                            </table>
                        )}
                    </div>
                </DialogContent>
            </Dialog>
        </>
    );
}
