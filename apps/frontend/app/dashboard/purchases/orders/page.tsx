'use client';

import { useState } from 'react';
import { useSearchParams } from 'next/navigation';
import { ClipboardList, Plus } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { PurchaseOrdersList } from '@/components/purchases/PurchaseOrdersList';
import { NewPurchaseOrderModal } from '@/components/purchases/NewPurchaseOrderModal';
import { PurchasesPageHeader } from '@/components/purchases/PurchasesPageHeader';
import { usePermissions } from '@/hooks/usePermissions';

export default function PurchaseOrdersPage() {
    const searchParams = useSearchParams();
    const { hasPermission } = usePermissions();
    const canCreate = hasPermission('create_purchases');
    const [newPoOpen, setNewPoOpen] = useState(searchParams.get('newPo') === '1');

    return (
        <div className="space-y-6 overflow-x-clip">
            <PurchasesPageHeader
                icon={<ClipboardList className="h-4 w-4" />}
                title="Purchase Orders"
                description="Create, send, and track purchase orders with distributors"
                action={canCreate ? (
                    <Button size="sm" className="w-full shrink-0 gap-1.5 sm:w-auto" onClick={() => setNewPoOpen(true)}>
                        <Plus className="h-4 w-4" />New PO
                    </Button>
                ) : undefined}
            />
            <PurchaseOrdersList />
            <NewPurchaseOrderModal open={newPoOpen} onOpenChange={setNewPoOpen} />
        </div>
    );
}
