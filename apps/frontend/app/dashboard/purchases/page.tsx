'use client';

import { useEffect, useState } from 'react';
import { useRouter, useSearchParams } from 'next/navigation';
import { ListChecks, Plus } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { ShortbookTab, AddToShortbook } from '@/components/purchases/ShortbookTab';
import { PurchasesPageHeader } from '@/components/purchases/PurchasesPageHeader';
import { usePermissions } from '@/hooks/usePermissions';

const LEGACY_TAB_ROUTES: Record<string, string> = {
    purchase_orders: '/dashboard/purchases/orders',
    invoices: '/dashboard/purchases/invoices',
    new: '/dashboard/purchases/new',
    distributors: '/dashboard/purchases/distributors',
    po_settings: '/dashboard/settings?tab=purchasing',
};

export default function PurchasesShortbookPage() {
    const searchParams = useSearchParams();
    const router = useRouter();
    const urlTab = searchParams.get('tab');
    const { hasPermission } = usePermissions();
    const canCreate = hasPermission('create_purchases');
    const [addShortbookOpen, setAddShortbookOpen] = useState(false);

    useEffect(() => {
        if (!urlTab) return;
        const target = LEGACY_TAB_ROUTES[urlTab];
        if (!target) return;
        const rest = new URLSearchParams(searchParams.toString());
        rest.delete('tab');
        const qs = rest.toString();
        const sep = target.includes('?') ? '&' : '?';
        router.replace(qs ? `${target}${sep}${qs}` : target);
    }, [urlTab, searchParams, router]);

    return (
        <div className="space-y-6 overflow-x-clip">
            <PurchasesPageHeader
                icon={<ListChecks className="h-4 w-4" />}
                title="Shortbook"
                description="Low-stock and customer demand items queued for distributor ordering"
                action={canCreate ? (
                    <Button size="sm" className="w-full shrink-0 gap-1.5 sm:w-auto" onClick={() => setAddShortbookOpen(true)}>
                        <Plus className="h-4 w-4" />Add to Shortbook
                    </Button>
                ) : undefined}
            />
            <ShortbookTab />
            <AddToShortbook open={addShortbookOpen} onClose={() => setAddShortbookOpen(false)} />
        </div>
    );
}
