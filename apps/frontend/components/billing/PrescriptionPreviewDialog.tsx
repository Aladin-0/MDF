'use client';

import React, { useEffect, useState } from 'react';
import { FileImage, ExternalLink, Download } from 'lucide-react';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';

export interface PrescriptionImageVersion {
    id: string;
    url: string | null;
    mimeType?: string;
    isActive?: boolean;
    createdAt?: string | null;
    uploadedByName?: string | null;
}

interface PrescriptionPreviewDialogProps {
    open: boolean;
    onClose: () => void;
    activeUrl?: string | null;
    history?: PrescriptionImageVersion[];
    initialIndex?: number;
    title?: string;
}

export async function downloadPrescriptionFile(url: string, filenameBase = 'prescription') {
    const ext = url.split('?')[0].split('.').pop() || 'webp';
    const filename = `${filenameBase}.${ext}`;
    try {
        const res = await fetch(url);
        const blob = await res.blob();
        const blobUrl = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = blobUrl;
        a.download = filename;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(blobUrl);
    } catch {
        window.open(url, '_blank', 'noopener,noreferrer');
    }
}

/** Displays the prescription photo/PDF with download and optional version history. */
export function PrescriptionPreviewDialog({
    open,
    onClose,
    activeUrl,
    history = [],
    initialIndex = 0,
    title = 'Prescription',
}: PrescriptionPreviewDialogProps) {
    const [selectedIdx, setSelectedIdx] = useState(initialIndex);

    useEffect(() => {
        if (open) setSelectedIdx(initialIndex);
    }, [open, initialIndex]);

    const items: PrescriptionImageVersion[] = history.length > 0
        ? history.filter((h) => Boolean(h.url))
        : (activeUrl ? [{ id: 'active', url: activeUrl, isActive: true }] : []);

    const current = items[selectedIdx] ?? items[0] ?? null;
    const url = current?.url ?? activeUrl ?? null;
    const isPdf = Boolean(
        current?.mimeType?.includes('pdf') ||
        url?.toLowerCase().endsWith('.pdf') ||
        url?.startsWith('data:application/pdf')
    );

    return (
        <Dialog open={open} onOpenChange={(v) => !v && onClose()}>
            <DialogContent className="max-w-2xl max-h-[90vh] flex flex-col bg-white text-slate-900">
                <DialogHeader className="flex flex-row items-center justify-between gap-3">
                    <DialogTitle className="flex items-center gap-2 text-base truncate">
                        <FileImage className="w-4 h-4 text-emerald-600 shrink-0" />
                        <span className="truncate">{title}</span>
                    </DialogTitle>
                    {url && (
                        <div className="flex items-center gap-2 mr-6 shrink-0">
                            <Button
                                type="button"
                                variant="outline"
                                size="sm"
                                className="h-7 text-xs"
                                onClick={() => downloadPrescriptionFile(url, title.replace(/[^a-z0-9_-]+/gi, '_'))}
                            >
                                <Download className="w-3.5 h-3.5 mr-1" /> Download
                            </Button>
                            <a
                                href={url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="inline-flex items-center gap-1 text-xs font-medium text-blue-600 hover:underline"
                            >
                                Open <ExternalLink className="w-3.5 h-3.5" />
                            </a>
                        </div>
                    )}
                </DialogHeader>

                {items.length > 1 && (
                    <div className="flex flex-wrap gap-1.5 border-b border-slate-100 pb-2">
                        {items.map((item, idx) => (
                            <Button
                                key={item.id}
                                type="button"
                                size="sm"
                                variant={idx === selectedIdx ? 'default' : 'outline'}
                                className="h-7 text-xs"
                                onClick={() => setSelectedIdx(idx)}
                            >
                                {item.isActive ? 'Latest' : `Previous #${items.length - idx}`}
                                {item.createdAt ? ` · ${new Date(item.createdAt).toLocaleDateString()}` : ''}
                            </Button>
                        ))}
                    </div>
                )}

                <div className="flex-1 min-h-0 overflow-auto rounded-lg border border-slate-200 bg-slate-50 flex items-center justify-center p-2">
                    {!url ? (
                        <p className="text-sm text-slate-500 py-8">No prescription file available.</p>
                    ) : isPdf ? (
                        <iframe src={url} title={title} className="w-full h-[65vh] rounded border-0 bg-white" />
                    ) : (
                        /* eslint-disable-next-line @next/next/no-img-element */
                        <img src={url} alt={title} className="max-h-[68vh] w-auto object-contain rounded" />
                    )}
                </div>
            </DialogContent>
        </Dialog>
    );
}
