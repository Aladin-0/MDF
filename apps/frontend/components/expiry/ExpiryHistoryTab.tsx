'use client';

import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { FileText, Loader2, Printer, Search } from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/table';
import { fetchExpiryChallanDetail, fetchExpiryChallans, type ExpiryChallanDetail, type ExpiryChallanSummary } from '@/lib/expiryApi';
import { formatCurrency } from '@/lib/gst';
import { useToast } from '@/hooks/use-toast';
import { apiErrorMessage } from '@/lib/apiError';

const fmtDate = (iso: string) => {
    const [y, m, d] = iso.slice(0, 10).split('-');
    return d && m && y ? `${d}-${m}-${y}` : iso;
};

export function ExpiryHistoryTab({ outletId, onOpenChallan }: { outletId: string; onOpenChallan: (c: ExpiryChallanDetail) => void }) {
    const { toast } = useToast();
    const [q, setQ] = useState('');
    const [kind, setKind] = useState<'ALL' | 'RETURN' | 'WRITEOFF'>('ALL');
    const [loadingId, setLoadingId] = useState<string | null>(null);

    const query = useQuery({
        queryKey: ['inventory', 'expiry', 'challans', outletId, kind, q],
        queryFn: () => fetchExpiryChallans(outletId, { kind: kind === 'ALL' ? '' : kind, q }),
        enabled: !!outletId,
        staleTime: 30_000,
    });

    const openDetail = async (row: ExpiryChallanSummary) => {
        setLoadingId(row.id);
        try {
            const detail = await fetchExpiryChallanDetail(outletId, row.id);
            onOpenChallan(detail);
        } catch (e) {
            toast({ variant: 'destructive', title: 'Could not load challan', description: apiErrorMessage(e, 'Please try again.') });
        } finally {
            setLoadingId(null);
        }
    };

    const rows = query.data?.data ?? [];

    return (
        <div className="space-y-4">
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
                <div className="relative flex-1">
                    <Search className="pointer-events-none absolute left-3 top-3 h-4 w-4 text-muted-foreground" />
                    <Input
                        value={q}
                        onChange={(e) => setQ(e.target.value)}
                        placeholder="Search challan no, distributor, medicine, batch, or bill no…"
                        className="bg-white pl-9"
                    />
                </div>
                <div className="flex gap-1.5">
                    {(['ALL', 'RETURN', 'WRITEOFF'] as const).map((k) => (
                        <Button key={k} type="button" size="sm" variant={kind === k ? 'default' : 'outline'} onClick={() => setKind(k)}>
                            {k === 'ALL' ? 'All' : k === 'RETURN' ? 'Return Challans' : 'Write-offs'}
                        </Button>
                    ))}
                </div>
            </div>

            {query.data && (
                <p className="text-xs text-muted-foreground">
                    Showing archived expiry records from <b>{fmtDate(query.data.from)}</b> to <b>{fmtDate(query.data.to)}</b> (retained 1+ year).
                </p>
            )}

            {query.isLoading ? (
                <div className="space-y-2"><Skeleton className="h-12 w-full" /><Skeleton className="h-40 w-full" /></div>
            ) : rows.length === 0 ? (
                <div className="flex flex-col items-center gap-2 rounded-xl border bg-card p-10 text-center">
                    <FileText className="h-10 w-10 text-muted-foreground" />
                    <p className="font-medium">No expiry challans yet</p>
                    <p className="max-w-md text-sm text-muted-foreground">
                        Whenever you create an Expiry Return Challan or remove expired stock from inventory, a permanent record is saved here for 1+ year.
                    </p>
                </div>
            ) : (
                <>
                    {/* Desktop table */}
                    <div className="hidden overflow-x-auto rounded-xl border bg-card md:block">
                        <Table>
                            <TableHeader>
                                <TableRow>
                                    <TableHead>Challan No.</TableHead>
                                    <TableHead>Date</TableHead>
                                    <TableHead>Type</TableHead>
                                    <TableHead>Distributor</TableHead>
                                    <TableHead className="text-right">Items</TableHead>
                                    <TableHead className="text-right">Packs</TableHead>
                                    {rows[0].grandTotal !== undefined && <TableHead className="text-right">Total</TableHead>}
                                    <TableHead className="text-right">Action</TableHead>
                                </TableRow>
                            </TableHeader>
                            <TableBody>
                                {rows.map((r) => (
                                    <TableRow key={r.id}>
                                        <TableCell className="font-semibold">{r.challanNo}</TableCell>
                                        <TableCell>{fmtDate(r.challanDate)}</TableCell>
                                        <TableCell>
                                            <Badge variant={r.kind === 'RETURN' ? 'default' : 'secondary'}>
                                                {r.kind === 'RETURN' ? 'Return Challan' : r.adjustmentType}
                                            </Badge>
                                        </TableCell>
                                        <TableCell>{r.distributorName}</TableCell>
                                        <TableCell className="text-right tabular-nums">{r.itemCount}</TableCell>
                                        <TableCell className="text-right tabular-nums">{r.totalPacks}</TableCell>
                                        {r.grandTotal !== undefined && <TableCell className="text-right font-medium tabular-nums">{formatCurrency(r.grandTotal)}</TableCell>}
                                        <TableCell className="text-right">
                                            <Button type="button" size="sm" variant="outline" disabled={loadingId === r.id} onClick={() => void openDetail(r)}>
                                                {loadingId === r.id ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Printer className="mr-1.5 h-3.5 w-3.5" />}
                                                View / Print
                                            </Button>
                                        </TableCell>
                                    </TableRow>
                                ))}
                            </TableBody>
                        </Table>
                    </div>

                    {/* Mobile cards */}
                    <div className="space-y-3 md:hidden">
                        {rows.map((r) => (
                            <div key={r.id} className="rounded-xl border bg-card p-3.5 space-y-2">
                                <div className="flex items-start justify-between gap-2">
                                    <div>
                                        <p className="font-semibold">{r.challanNo}</p>
                                        <p className="text-xs text-muted-foreground">{fmtDate(r.challanDate)} · {r.distributorName}</p>
                                    </div>
                                    <Badge variant={r.kind === 'RETURN' ? 'default' : 'secondary'}>
                                        {r.kind === 'RETURN' ? 'Return' : r.adjustmentType}
                                    </Badge>
                                </div>
                                <div className="flex items-center justify-between text-sm">
                                    <span className="text-muted-foreground">{r.itemCount} items · {r.totalPacks} packs</span>
                                    {r.grandTotal !== undefined && <span className="font-semibold tabular-nums">{formatCurrency(r.grandTotal)}</span>}
                                </div>
                                <Button type="button" size="sm" variant="outline" className="w-full" disabled={loadingId === r.id} onClick={() => void openDetail(r)}>
                                    {loadingId === r.id ? <Loader2 className="mr-1.5 h-3.5 w-3.5 animate-spin" /> : <Printer className="mr-1.5 h-3.5 w-3.5" />}
                                    View / Print Challan
                                </Button>
                            </div>
                        ))}
                    </div>
                </>
            )}
        </div>
    );
}
