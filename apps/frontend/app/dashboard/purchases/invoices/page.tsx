'use client';

import Link from 'next/link';
import { useRouter, useSearchParams } from 'next/navigation';
import { FileText, Plus } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { PurchasesList } from '@/components/purchases/PurchasesList';
import { PurchasesPageHeader } from '@/components/purchases/PurchasesPageHeader';
import { usePermissions } from '@/hooks/usePermissions';

export default function PurchaseInvoicesPage() {
    const router = useRouter();
    const searchParams = useSearchParams();
    const highlightId = searchParams.get('highlight');
    const { hasPermission } = usePermissions();
    const canEdit = hasPermission('edit_purchases');
    const canCreate = hasPermission('create_purchases');

    return (
        <div className="space-y-6 overflow-x-clip">
            <PurchasesPageHeader
                icon={<FileText className="h-4 w-4" />}
                title="Purchase Invoices"
                description="Record and manage purchase invoices (GRN) from distributors"
                action={canCreate ? (
                    <Button asChild size="sm" className="w-full shrink-0 gap-1.5 sm:w-auto">
                        <Link href="/dashboard/purchases/new">
                            <Plus className="h-4 w-4" />New Purchase
                        </Link>
                    </Button>
                ) : undefined}
            />
            <PurchasesList
                onEditInvoice={canEdit ? (inv) => router.push(`/dashboard/purchases/new?editId=${encodeURIComponent(inv.id)}`) : undefined}
                onScanSuccess={canCreate ? (draftId) => router.push(`/dashboard/purchases/new?scanId=${encodeURIComponent(draftId)}`) : undefined}
                highlightInvoiceId={highlightId}
                onClearHighlight={() => router.replace('/dashboard/purchases/invoices')}
            />
        </div>
    );
}
