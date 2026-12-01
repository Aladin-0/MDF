'use client';

import { useState } from 'react';
import { Loader2 } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { DistributorCombobox } from '@/components/shared/DistributorCombobox';
import { ModalSection, ModalShell } from '@/components/shared/ModalShell';
import { apiErrorMessage } from '@/lib/apiError';
import { createExpiryReturnChallan, type ExpiryChallanDetail } from '@/lib/expiryApi';
import type { ExpiryRow } from '@/lib/expiryManager';

interface Props {
    rows: ExpiryRow[];
    outletId: string;
    distributors: { id: string; name: string }[];
    onClose: () => void;
    onCreated: (challan: ExpiryChallanDetail) => void;
}

export function CreateChallanDialog({ rows, outletId, distributors, onClose, onCreated }: Props) {
    const firstDist = rows.find((r) => r.distributorId)?.distributorId ?? '';
    const [distributorId, setDistributorId] = useState<string>(firstDist);
    const [notes, setNotes] = useState('Exp. Goods Not For Re-Use');
    const [password, setPassword] = useState('');
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');

    const submit = async () => {
        if (!password.trim() || busy) return;
        setBusy(true);
        setError('');
        try {
            const challan = await createExpiryReturnChallan(outletId, {
                distributorId: distributorId || null,
                notes: notes.trim(),
                password,
                items: rows.map((r) => ({ batchId: r.id })),
            });
            onCreated(challan);
        } catch (e) {
            setError(apiErrorMessage(e, 'Could not create the expiry challan.'));
        } finally {
            setBusy(false);
        }
    };

    return (
        <ModalShell
            open
            onClose={onClose}
            title={`Create Expiry Return Challan (${rows.length} ${rows.length === 1 ? 'batch' : 'batches'})`}
            size="md"
            footer={(
                <>
                    <Button type="button" className="flex-1" disabled={!password.trim() || busy} onClick={() => void submit()}>
                        {busy && <Loader2 className="mr-2 h-4 w-4 animate-spin" />}
                        Create &amp; Print Challan
                    </Button>
                    <Button type="button" variant="outline" onClick={onClose} disabled={busy}>Cancel</Button>
                </>
            )}
        >
            <p className="text-sm text-muted-foreground">
                Combines all {rows.length} selected {rows.length === 1 ? 'batch' : 'batches'} (even from different purchase bills) onto one Expiry Challan, removes them from stock, and saves the record for 1+ year.
            </p>

            <ModalSection title="Distributor &amp; Note">
                <div className="space-y-4">
                    <div className="space-y-1.5">
                        <Label>Distributor</Label>
                        <DistributorCombobox
                            value={distributorId}
                            onChange={setDistributorId}
                            distributors={distributors}
                            clearLabel="No distributor selected"
                            placeholder="Select distributor…"
                        />
                    </div>
                    <div className="space-y-1.5">
                        <Label htmlFor="challan-notes">Challan note</Label>
                        <Input id="challan-notes" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Exp. Goods Not For Re-Use" />
                    </div>
                </div>
            </ModalSection>

            <ModalSection title="Confirm">
                <div className="space-y-1.5">
                    <Label htmlFor="challan-pw">Your password or PIN</Label>
                    {/* Masked text instead of type=password so Chrome does not autofill the note box */}
                    <Input
                        id="challan-pw"
                        type="text"
                        autoComplete="off"
                        style={{ WebkitTextSecurity: 'disc' } as React.CSSProperties}
                        value={password}
                        onChange={(e) => setPassword(e.target.value)}
                        placeholder="Enter your password or PIN"
                    />
                </div>
            </ModalSection>

            {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
        </ModalShell>
    );
}
