'use client';

import Link from 'next/link';
import { Plus, Users } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { DistributorsTab } from '@/components/purchases/DistributorsTab';
import { PurchasesPageHeader } from '@/components/purchases/PurchasesPageHeader';
import { usePermissions } from '@/hooks/usePermissions';

export default function DistributorsPage() {
    const { hasPermission } = usePermissions();
    const canCreate = hasPermission('create_purchases');

    return (
        <div className="space-y-6 overflow-x-clip">
            <PurchasesPageHeader
                icon={<Users className="h-4 w-4" />}
                title="Distributors"
                description="Manage supplier profiles, drug licenses, credit terms, and payables"
                action={canCreate ? (
                    <Button asChild size="sm" className="w-full shrink-0 gap-1.5 sm:w-auto">
                        <Link href="/dashboard/purchases/new">
                            <Plus className="h-4 w-4" />New Purchase
                        </Link>
                    </Button>
                ) : undefined}
            />
            <DistributorsTab />
        </div>
    );
}
