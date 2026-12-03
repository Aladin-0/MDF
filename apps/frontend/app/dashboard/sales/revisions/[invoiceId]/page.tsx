'use client';

import { useState, useEffect } from 'react';
import { useRouter } from 'next/navigation';
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Separator } from '@/components/ui/separator';
import { api } from '@/lib/api';
import { useAuthStore } from '@/store/authStore';
import { ArrowLeft, Clock, User, AlertCircle, FileText, IndianRupee, ArrowRight, FileImage, Download, Eye } from 'lucide-react';
import { format } from 'date-fns';
import { InvoicePreviewModal } from '@/components/billing/InvoicePreviewModal';
import { PrescriptionPreviewDialog, PrescriptionImageVersion, downloadPrescriptionFile } from '@/components/billing/PrescriptionPreviewDialog';

function adaptSnapshot(raw: any) {
    if (!raw) return null;
    return {
        ...raw,
        invoiceNo: raw.invoiceNo || raw.header?.invoice_no || raw.invoice_no || 'INV',
        invoiceDate: raw.invoiceDate || raw.header?.invoice_date || raw.invoice_date || raw.createdAt,
        createdAt: raw.createdAt || raw.header?.invoice_date || raw.invoice_date,
        customer: raw.customer || (raw.header?.customer_name ? { name: raw.header.customer_name } : undefined),
        customerName: raw.customerName || raw.header?.customer_name,
        doctor: raw.doctor || (raw.header?.doctor_name ? { name: raw.header.doctor_name } : undefined),
        doctorName: raw.doctorName || raw.header?.doctor_name,
        grandTotal: raw.grandTotal ?? (raw.financial?.grand_total ? Number(raw.financial.grand_total) : 0),
        subtotal: raw.subtotal ?? (raw.financial?.subtotal ? Number(raw.financial.subtotal) : 0),
        taxableAmount: raw.taxableAmount ?? (raw.financial?.taxable_amount ? Number(raw.financial.taxable_amount) : 0),
        gstAmount: raw.gstAmount ?? (raw.financial?.gst_amount ? Number(raw.financial.gst_amount) : 0),
        amountPaid: raw.amountPaid ?? (raw.financial?.amount_paid ? Number(raw.financial.amount_paid) : 0),
        amountDue: raw.amountDue ?? (raw.financial?.amount_due ? Number(raw.financial.amount_due) : 0),
        items: (raw.items || []).map((it: any) => ({
            ...it,
            productName: it.productName || it.product_name || it.name,
            batchNo: it.batchNo || it.batch_no,
            expiryDate: it.expiryDate || it.expiry_date,
            qtyStrips: it.qtyStrips ?? it.qty_strips ?? 0,
            qtyLoose: it.qtyLoose ?? it.qty_loose ?? 0,
            rate: Number(it.rate ?? it.sale_rate ?? 0),
            mrp: Number(it.mrp ?? 0),
            discountPct: Number(it.discountPct ?? it.discount_pct ?? 0),
            totalAmount: Number(it.totalAmount ?? it.total_amount ?? 0),
        })),
    };
}

export default function RevisionDetailPage({ params }: { params: { invoiceId: string } }) {
    const router = useRouter();
    const { invoiceId } = params;
    const [loading, setLoading] = useState(true);
    const [data, setData] = useState<any>(null);
    const [error, setError] = useState('');
    const outlet = useAuthStore(s => s.user?.outlet);

    // NEW: State for the invoice preview modal
    const [previewSnapshot, setPreviewSnapshot] = useState<any>(null);
    const [rxModalIndex, setRxModalIndex] = useState<number | null>(null);

    useEffect(() => {
        if (!outlet) return;
        api.get(`/audit/revisions/sale/${invoiceId}/`, { params: { outletId: outlet.id } })
            .then(res => {
                setData(res.data);
                setLoading(false);
            })
            .catch(err => {
                console.error(err);
                setError('Failed to load revision details.');
                setLoading(false);
            });
    }, [invoiceId, outlet]);

    if (loading) return <div className="p-8 text-center animate-pulse">Loading history...</div>;
    if (error) return <div className="p-8 text-center text-red-500">{error}</div>;
    if (!data) return null;

    const { record: invoice, revisions } = data;

    return (
        <div className="space-y-6 max-w-5xl mx-auto p-0 sm:p-4 md:p-6 lg:p-8 animate-in fade-in slide-in-from-bottom-4 duration-500">
            <Button variant="ghost" onClick={() => router.back()} className="mb-2 hover:bg-gray-100">
                <ArrowLeft className="mr-2 h-4 w-4" /> Back
            </Button>

            <div className="flex flex-col gap-3 sm:flex-row sm:justify-between sm:items-center bg-white p-4 sm:p-6 rounded-xl shadow-sm border border-gray-100">
                <div className="min-w-0">
                    <h1 className="text-xl sm:text-2xl font-bold text-gray-900 flex items-center gap-2 break-words">
                        <FileText className="h-6 w-6 text-primary shrink-0" />
                        Invoice History: {invoice.invoiceNo}
                    </h1>
                    <div className="flex flex-wrap gap-x-4 gap-y-1 mt-2 text-sm text-gray-500">
                        <span className="flex items-center gap-1"><Clock className="h-4 w-4" /> Created: {format(new Date(invoice.createdAt), 'dd MMM yyyy, hh:mm a')}</span>
                        <span className="flex items-center gap-1"><User className="h-4 w-4" /> By: {invoice.createdBy}</span>
                    </div>
                </div>
                {invoice.isCancelled && (
                    <Badge variant="destructive" className="px-4 py-2 text-sm">
                        CANCELLED on {format(new Date(invoice.cancelledAt), 'dd MMM yyyy')}
                    </Badge>
                )}
            </div>

            {/* Prescription Photos: placed right under the invoice header for immediate visibility */}
            {(invoice.prescriptionImages?.length ?? 0) > 0 && (
                <Card className="bg-white rounded-xl shadow-sm border border-gray-100">
                    <CardHeader className="px-4 sm:px-6 pt-4 pb-3 border-b border-gray-100">
                        <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-2">
                                <div className="p-1.5 rounded-lg bg-emerald-50 text-emerald-600">
                                    <FileImage className="h-4 w-4" />
                                </div>
                                <div>
                                    <CardTitle className="text-sm font-semibold text-gray-900">
                                        Prescription Photos ({invoice.prescriptionImages.length})
                                    </CardTitle>
                                    <CardDescription className="text-xs text-gray-500">
                                        Latest and previous prescription uploads preserved across invoice modifications
                                    </CardDescription>
                                </div>
                            </div>
                        </div>
                    </CardHeader>
                    <CardContent className="p-4 sm:p-6">
                        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                            {(invoice.prescriptionImages as PrescriptionImageVersion[]).map((rx, idx) => {
                                const isPdf = Boolean(rx.mimeType?.includes('pdf') || rx.url?.toLowerCase().endsWith('.pdf'));
                                return (
                                    <div
                                        key={rx.id}
                                        className={`flex items-center gap-3.5 p-3 rounded-xl border transition-colors ${
                                            rx.isActive
                                                ? 'border-emerald-200 bg-emerald-50/30'
                                                : 'border-gray-200 bg-gray-50/50 hover:bg-gray-50'
                                        }`}
                                    >
                                        <button
                                            type="button"
                                            onClick={() => rx.url && setRxModalIndex(idx)}
                                            className="w-16 h-16 rounded-lg border border-gray-200 bg-white overflow-hidden shrink-0 flex items-center justify-center hover:ring-2 hover:ring-primary/40 transition-all cursor-pointer"
                                            title="Click to preview"
                                        >
                                            {rx.url && !isPdf ? (
                                                /* eslint-disable-next-line @next/next/no-img-element */
                                                <img src={rx.url} alt={`Rx ${idx + 1}`} className="w-full h-full object-cover" />
                                            ) : (
                                                <FileText className="w-6 h-6 text-gray-400" />
                                            )}
                                        </button>

                                        <div className="min-w-0 flex-1">
                                            <div className="flex items-center gap-2">
                                                <Badge
                                                    variant="outline"
                                                    className={
                                                        rx.isActive
                                                            ? 'bg-emerald-100 text-emerald-800 border-emerald-200 text-[11px] font-semibold'
                                                            : 'bg-white text-gray-600 border-gray-200 text-[11px]'
                                                    }
                                                >
                                                    {rx.isActive ? 'Latest' : `Previous #${invoice.prescriptionImages.length - idx}`}
                                                </Badge>
                                            </div>
                                            <p className="text-xs font-medium text-gray-700 mt-1.5 truncate">
                                                {rx.createdAt ? format(new Date(rx.createdAt), 'dd MMM yyyy, hh:mm a') : ''}
                                            </p>
                                            {rx.uploadedByName && (
                                                <p className="text-[11px] text-gray-500 truncate mt-0.5">
                                                    Uploaded by {rx.uploadedByName}
                                                </p>
                                            )}
                                        </div>

                                        {rx.url && (
                                            <div className="flex flex-col sm:flex-row items-end sm:items-center gap-1.5 shrink-0">
                                                <Button
                                                    variant="outline"
                                                    size="sm"
                                                    className="h-8 px-2.5 text-xs bg-white"
                                                    onClick={() => setRxModalIndex(idx)}
                                                >
                                                    <Eye className="h-3.5 w-3.5 mr-1" /> View
                                                </Button>
                                                <Button
                                                    variant="outline"
                                                    size="sm"
                                                    className="h-8 px-2.5 text-xs bg-white"
                                                    title="Download Rx"
                                                    onClick={() => downloadPrescriptionFile(rx.url!, `${invoice.invoiceNo}_rx_${idx + 1}`)}
                                                >
                                                    <Download className="h-3.5 w-3.5" />
                                                </Button>
                                            </div>
                                        )}
                                    </div>
                                );
                            })}
                        </div>
                    </CardContent>
                </Card>
            )}

            <div className="relative border-l-2 border-gray-200 ml-3 sm:ml-4 pl-6 sm:pl-8 py-4 space-y-8 sm:space-y-12">
                {revisions.length === 0 ? (
                    <div className="text-gray-500 italic">No revisions found for this invoice.</div>
                ) : (
                    revisions.map((rev: any, idx: number) => (
                        <div key={rev.id} className="relative">
                            <div className="absolute -left-[33px] sm:-left-[41px] bg-white border-2 border-primary rounded-full p-1.5 shadow-sm">
                                <Clock className="h-4 w-4 text-primary" />
                            </div>
                            
                            <Card className="border-0 shadow-lg ring-1 ring-black/5 overflow-hidden">
                                <div className="bg-gray-50/80 px-4 sm:px-6 py-4 border-b flex flex-wrap gap-2 justify-between items-center">
                                    <div>
                                        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                                            <Badge className="bg-primary/10 text-primary hover:bg-primary/20">{rev.revision_number}</Badge>
                                            <span className="text-sm font-medium text-gray-600">{format(new Date(rev.created_at), 'dd MMM yyyy, hh:mm a')}</span>
                                        </div>
                                    </div>
                                    <div className="text-sm font-medium text-gray-600 flex items-center gap-2">
                                        <User className="h-4 w-4" /> {rev.modified_by ? rev.modified_by.name : 'System'}
                                    </div>
                                </div>
                                <CardContent className="p-4 sm:p-6 space-y-6">
                                    <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
                                        <div className="space-y-4">
                                            <div>
                                                <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-1">Action Type</h4>
                                                <p className="text-gray-900 font-medium">{rev.revision_type.replace(/_/g, ' ').toUpperCase()}</p>
                                            </div>
                                            <div>
                                                <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-wider mb-1">Reason</h4>
                                                <div className="bg-yellow-50 text-yellow-800 p-3 rounded-md text-sm border border-yellow-100 flex gap-2 break-words">
                                                    <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
                                                    <div className="min-w-0">
                                                        <strong>{rev.reason_code}</strong>: {rev.reason_text}
                                                    </div>
                                                </div>
                                            </div>
                                        </div>
                                        
                                        <div className="bg-gray-50 rounded-lg p-4 border space-y-3">
                                            <h4 className="text-xs font-semibold text-gray-400 uppercase tracking-wider">Financial Impact</h4>
                                            
                                            <div className="flex justify-between items-center">
                                                <span className="text-sm text-gray-600">Old Total</span>
                                                <span className="font-mono">₹{rev.old_snapshot_json?.financial?.grand_total || '0.00'}</span>
                                            </div>
                                            
                                            <div className="flex justify-between items-center">
                                                <span className="text-sm text-gray-600">New Total</span>
                                                <span className="font-mono">₹{rev.new_snapshot_json?.financial?.grand_total || '0.00'}</span>
                                            </div>
                                            
                                            <Separator />
                                            
                                            <div className="flex justify-between items-center font-medium">
                                                <span>Difference</span>
                                                <span className={
                                                    (parseFloat(rev.new_snapshot_json?.financial?.grand_total || '0') - parseFloat(rev.old_snapshot_json?.financial?.grand_total || '0')) > 0
                                                        ? 'text-red-600'
                                                        : (parseFloat(rev.new_snapshot_json?.financial?.grand_total || '0') - parseFloat(rev.old_snapshot_json?.financial?.grand_total || '0')) < 0
                                                            ? 'text-green-600'
                                                            : 'text-gray-600'
                                                }>
                                                    {((parseFloat(rev.new_snapshot_json?.financial?.grand_total || '0') - parseFloat(rev.old_snapshot_json?.financial?.grand_total || '0')) > 0 ? '+' : '')}
                                                    ₹{(parseFloat(rev.new_snapshot_json?.financial?.grand_total || '0') - parseFloat(rev.old_snapshot_json?.financial?.grand_total || '0')).toFixed(2)}
                                                </span>
                                            </div>
                                            {(() => {
                                                const oldPm = (rev.old_snapshot_json?.header?.payment_mode || rev.old_snapshot_json?.financial?.payment_mode || rev.old_snapshot_json?.paymentMode || '').toUpperCase();
                                                const newPm = (rev.new_snapshot_json?.header?.payment_mode || rev.new_snapshot_json?.financial?.payment_mode || rev.new_snapshot_json?.paymentMode || '').toUpperCase();
                                                if (!oldPm || !newPm || oldPm === newPm) return null;
                                                return (
                                                    <div className="flex justify-between items-center text-sm pt-1">
                                                        <span className="text-gray-600">Payment Mode</span>
                                                        <span className="font-semibold text-blue-700">{oldPm} → {newPm}</span>
                                                    </div>
                                                );
                                            })()}

                                            {/* NEW: Action buttons for previewing snapshots */}
                                            <div className="pt-3 mt-3 border-t border-gray-200 flex flex-wrap gap-3">
                                                {rev.old_snapshot_json && (
                                                    <Button 
                                                        variant="outline" 
                                                        size="sm" 
                                                        className="flex-1 bg-white hover:bg-gray-100"
                                                        onClick={() => setPreviewSnapshot(rev.old_snapshot_json)}
                                                    >
                                                        <FileText className="h-4 w-4 mr-2 text-gray-500" />
                                                        Preview Original
                                                    </Button>
                                                )}
                                                {rev.new_snapshot_json && (
                                                    <Button 
                                                        variant="outline" 
                                                        size="sm" 
                                                        className="flex-1 bg-white hover:bg-gray-100 border-primary/20 hover:border-primary/50 text-primary"
                                                        onClick={() => setPreviewSnapshot(rev.new_snapshot_json)}
                                                    >
                                                        <FileText className="h-4 w-4 mr-2" />
                                                        Preview Modified
                                                    </Button>
                                                )}
                                            </div>
                                        </div>
                                    </div>

                                    {rev.resulting_invoice_id && (
                                        <div className="mt-4 pt-4 border-t flex flex-col gap-2 sm:flex-row sm:justify-between sm:items-center bg-blue-50/50 p-4 rounded-lg">
                                            <span className="text-sm text-blue-800 font-medium flex items-center gap-2">
                                                <ArrowRight className="h-4 w-4" /> Replaced by new invoice
                                            </span>
                                            <Button size="sm" onClick={() => router.push(`/dashboard/sales/${rev.resulting_invoice_id}`)}>
                                                View Replacement Invoice
                                            </Button>
                                        </div>
                                    )}
                                </CardContent>
                            </Card>
                        </div>
                    ))
                )}
                
                {/* Original Creation Event marker */}
                <div className="relative">
                    <div className="absolute -left-[33px] sm:-left-[41px] bg-green-100 border-2 border-green-500 rounded-full p-1.5 shadow-sm">
                        <FileText className="h-4 w-4 text-green-600" />
                    </div>
                    <div className="text-sm font-medium text-gray-500 pt-1">
                        Original Invoice Created
                    </div>
                </div>
            </div>

            {/* NEW: Mount the preview modal */}
            <InvoicePreviewModal
                isOpen={!!previewSnapshot}
                onClose={() => setPreviewSnapshot(null)}
                invoice={adaptSnapshot(previewSnapshot)}
            />
            <PrescriptionPreviewDialog
                open={rxModalIndex !== null}
                onClose={() => setRxModalIndex(null)}
                history={invoice.prescriptionImages || []}
                initialIndex={rxModalIndex ?? 0}
                title={`Prescription History · ${invoice.invoiceNo}`}
            />
        </div>
    );
}
