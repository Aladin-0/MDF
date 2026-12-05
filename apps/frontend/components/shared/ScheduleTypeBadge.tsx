'use client';

import React from 'react';
import { PRESCRIPTION_REQUIRED_SCHEDULES, SCHEDULE_BADGE_COLORS, SCHEDULE_TYPE_OPTIONS } from '@/constants/scheduleTypes';
import { cn } from '@/lib/utils';

interface ScheduleTypeBadgeProps {
    type?: string | null;
    size?: 'xs' | 'sm';
    hideOtc?: boolean;
    className?: string;
}

const LABEL_BY_TYPE: Record<string, string> = Object.fromEntries(
    SCHEDULE_TYPE_OPTIONS.map((o) => [o.value, o.label])
);

/** Color-coded pill showing a product's regulatory schedule type (H, H1, X, G, C, Narcotic, etc.). */
export function ScheduleTypeBadge({
    type,
    size = 'xs',
    hideOtc = false,
    className,
}: ScheduleTypeBadgeProps) {
    const clean = (type || '').trim();
    if (!clean) return null;
    if (hideOtc && clean.toUpperCase() === 'OTC') return null;

    const isRxRequired = (PRESCRIPTION_REQUIRED_SCHEDULES as readonly string[]).includes(clean);
    const colors = SCHEDULE_BADGE_COLORS[clean] ?? (isRxRequired ? 'bg-red-50 text-red-600 border-red-200' : 'bg-slate-100 text-slate-600 border-slate-200');
    const sizes = size === 'sm'
        ? 'px-2 py-0.5 text-xs'
        : 'px-1.5 py-0.2 text-[9px] leading-tight';

    return (
        <span
            data-testid={`schedule-badge-${clean}`}
            title={`${LABEL_BY_TYPE[clean] ?? clean}${isRxRequired ? ' (Prescription required)' : ''}`}
            className={cn(
                'inline-flex items-center rounded-full border font-bold tracking-wide shrink-0',
                colors,
                sizes,
                className,
            )}
        >
            {clean}
        </span>
    );
}
