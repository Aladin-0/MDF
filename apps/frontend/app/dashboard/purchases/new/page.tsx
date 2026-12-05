'use client';

import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { useQuery } from '@tanstack/react-query';
import { Edit, Loader2 } from 'lucide-react';
import { NewPurchaseForm } from '@/components/purchases/NewPurchaseForm';
import { purchasesApi } from '@/lib/apiClient';
import { useOutletId } from '@/hooks/useOutletId';
import { PurchaseInvoiceFull } from '@/types';

export default function NewPurchasePage() {
    const router = useRouter();
    const searchParams = useSearchParams();
    const outletId = useOutletId();
    const editId = searchParams.get('editId');
    const scanId = searchParams.get('scanId');

    const { data: loadedInvoice, isLoading } = useQuery({
        queryKey: ['purchase-invoice', editId, outletId],
        queryFn: () => purchasesApi.getById(editId!, outletId || undefined),
        enabled: !!editId,
    });

    const invoiceToEdit: PurchaseInvoiceFull | null = scanId
        ? ({ id: scanId, status: 'SAVED' } as unknown as PurchaseInvoiceFull)
        : (loadedInvoice ?? null);

    const isEditingPosted = !!editId && !!loadedInvoice && !['SAVED', 'DRAFT'].includes(String(loadedInvoice.status));

    if (editId && isLoading) {
        return (
            <div className="flex items-center justify-center py-16 text-sm text-muted-foreground gap-2">
                <Loader2 className="h-4 w-4 animate-spin" />
                Loading purchase invoice…
            </div>
        );
    }

    return (
        <div className="w-full min-w-0 bg-slate-100/60 xl:min-h-[calc(100dvh-6rem)]">
            {isEditingPosted && invoiceToEdit && (
                <div className="mb-4 flex items-center gap-2 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
                    <Edit className="h-4 w-4 shrink-0 text-amber-600" />
                    <span>
                        You are <strong>editing</strong> invoice <strong>{invoiceToEdit.invoiceNo}</strong>. Changes will be synced across inventory, ledgers and journal entries.
                    </span>
                    <Link href="/dashboard/purchases/invoices" className="ml-auto text-amber-600 hover:text-amber-800 underline text-xs">
                        Cancel Edit
                    </Link>
                </div>
            )}
            <NewPurchaseForm
                onSuccess={(updatedId) => {
                    const targetId = updatedId || invoiceToEdit?.id;
                    router.push(targetId ? `/dashboard/purchases/invoices?highlight=${encodeURIComponent(targetId)}` : '/dashboard/purchases/invoices');
                }}
                invoiceToEdit={invoiceToEdit}
            />
        </div>
    );
}
