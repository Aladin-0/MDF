'use client';

import React from 'react';
import { Separator } from '@/components/ui/separator';

interface PurchasesPageHeaderProps {
    icon: React.ReactNode;
    title: string;
    description: string;
    action?: React.ReactNode;
}

export function PurchasesPageHeader({ icon, title, description, action }: PurchasesPageHeaderProps) {
    return (
        <>
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between sm:gap-4">
                <div className="space-y-1">
                    <div className="flex items-center gap-2.5">
                        <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-primary/10 text-primary">
                            {icon}
                        </div>
                        <h1 className="text-2xl font-bold tracking-tight">{title}</h1>
                    </div>
                    <p className="pl-[46px] text-sm text-muted-foreground">{description}</p>
                </div>
                {action}
            </div>
            <Separator />
        </>
    );
}
