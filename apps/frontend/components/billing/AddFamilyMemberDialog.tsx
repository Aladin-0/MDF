'use client';

import { useState } from 'react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { ModalShell, ModalSection } from '@/components/shared/ModalShell';
import { api } from '@/lib/api';
import { apiErrorMessage } from '@/lib/apiError';
import { cn } from '@/lib/utils';
import { CustomerLookup, LookupResult } from '@/components/customers/CustomerLookup';
import type { FamilyMember } from '@/types';

interface Props {
    open: boolean;
    onClose: () => void;
    outletId: string;
    /** The customer whose account the person will bill under (their ledger, balance and credit limit are shared). */
    ownerId: string;
    ownerName: string;
    ownerPhone: string;
    onAdded: (member: FamilyMember) => void;
}

const toMember = (d: any): FamilyMember => ({
    id: d.id,
    name: d.name,
    relationship: d.relationship,
    gender: d.gender,
    age: d.age,
    phone: d.phone,
});

const serverReason = (err: unknown) => (err as any)?.response?.data?.detail ?? apiErrorMessage(err);

function ageToDob(ageStr: string): string | undefined {
    const yrs = parseInt(ageStr, 10);
    if (!Number.isFinite(yrs) || yrs <= 0 || yrs > 120) return undefined;
    const now = new Date();
    const year = now.getFullYear() - yrs;
    const month = String(now.getMonth() + 1).padStart(2, '0');
    const day = String(now.getDate()).padStart(2, '0');
    return `${year}-${month}-${day}`;
}

/** Add a patient billed under the same mobile number & account: just enter their name and press Enter. */
export function AddFamilyMemberDialog({ open, onClose, outletId, ownerId, ownerName, ownerPhone, onAdded }: Props) {
    const [mode, setMode] = useState<'new' | 'existing'>('new');
    const [name, setName] = useState('');
    const [age, setAge] = useState('');
    const [gender, setGender] = useState<'M' | 'F' | ''>('');
    const [phone, setPhone] = useState('');
    const [picked, setPicked] = useState<LookupResult | null>(null);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState<string | null>(null);

    const reset = () => {
        setName('');
        setAge('');
        setGender('');
        setPhone('');
        setPicked(null);
        setError(null);
        setMode('new');
    };
    const close = () => {
        reset();
        onClose();
    };

    const phoneOk = !phone || /^[6-9]\d{9}$/.test(phone);
    const ageOk = !age || (/^\d{1,3}$/.test(age) && Number(age) > 0 && Number(age) <= 120);
    const canSubmit = !busy && (mode === 'new' ? !!name.trim() && phoneOk && ageOk : !!picked);

    const submit = async () => {
        if (!canSubmit) return;
        setBusy(true);
        setError(null);
        try {
            const res = mode === 'new'
                ? await api.post('/customers/', {
                    outletId,
                    name: name.trim(),
                    accountHolderId: ownerId,
                    // blank mobile = shares the primary account's number (server fills it in)
                    phone: phone || undefined,
                    gender: gender || undefined,
                    dob: ageToDob(age),
                })
                : await api.post(`/customers/${picked!.id}/account/`, {
                    outletId,
                    accountHolderId: ownerId,
                });
            onAdded(toMember(res.data));
            close();
        } catch (err) {
            setError(serverReason(err));
        } finally {
            setBusy(false);
        }
    };

    return (
        <ModalShell
            open={open}
            onClose={close}
            title="Add Patient to Account"
            size="md"
            footer={
                <>
                    <Button onClick={submit} disabled={!canSubmit} className="flex-1">
                        {busy ? 'Saving...' : mode === 'new' ? 'Add Patient' : 'Link Patient'}
                    </Button>
                    <Button variant="outline" onClick={close} disabled={busy}>Cancel</Button>
                </>
            }
        >
            <p className="text-sm text-muted-foreground">
                Billed to <span className="font-semibold text-foreground">{ownerName}</span>
                {ownerPhone ? ` (${ownerPhone})` : ''}: shared ledger &amp; balance, separate prescription history.
            </p>

            {mode === 'new' ? (
                <ModalSection title="Patient Details">
                    <form autoComplete="off" className="grid grid-cols-1 sm:grid-cols-2 gap-4" onSubmit={(e) => { e.preventDefault(); submit(); }}>
                        <div className="space-y-1.5 sm:col-span-2">
                            <Label>Patient Name *</Label>
                            <Input
                                aria-label="Patient Name"
                                name="fm-name"
                                autoFocus
                                value={name}
                                placeholder="e.g. Sunita Salve"
                                onChange={(e) => setName(e.target.value)}
                            />
                        </div>
                        <div className="space-y-1.5">
                            <Label>Age (yrs)</Label>
                            <Input
                                aria-label="Age"
                                name="fm-age"
                                inputMode="numeric"
                                value={age}
                                placeholder="Optional"
                                onChange={(e) => setAge(e.target.value.replace(/\D/g, '').slice(0, 3))}
                                className={cn(!ageOk && 'border-red-400')}
                            />
                            {!ageOk && <p className="text-xs text-red-500">Enter an age between 1 and 120.</p>}
                        </div>
                        <div className="space-y-1.5">
                            <Label>Gender</Label>
                            <div className="flex gap-2">
                                {(['M', 'F'] as const).map((g) => (
                                    <button
                                        key={g}
                                        type="button"
                                        onClick={() => setGender(gender === g ? '' : g)}
                                        className={cn(
                                            'flex-1 h-9 rounded-md border text-sm font-medium transition-colors',
                                            gender === g
                                                ? 'border-primary bg-primary/10 text-primary'
                                                : 'border-input bg-background hover:bg-muted text-muted-foreground'
                                        )}
                                    >
                                        {g === 'M' ? 'Male' : 'Female'}
                                    </button>
                                ))}
                            </div>
                        </div>
                        <div className="space-y-1.5 sm:col-span-2">
                            <Label>Mobile Number</Label>
                            <Input
                                aria-label="Mobile Number"
                                name="fm-mobile"
                                type="tel"
                                inputMode="numeric"
                                value={phone}
                                placeholder={ownerPhone ? `Same as ${ownerName} (${ownerPhone})` : 'Optional'}
                                onChange={(e) => setPhone(e.target.value.replace(/\D/g, '').slice(0, 10))}
                                className={cn(!phoneOk && 'border-red-400')}
                            />
                            {!phoneOk && <p className="text-xs text-red-500">Enter a valid 10-digit mobile number.</p>}
                        </div>
                        <button type="submit" className="hidden" aria-hidden tabIndex={-1} />
                    </form>
                </ModalSection>
            ) : (
                <ModalSection title="Existing customer">
                    {picked ? (
                        <div className="flex items-center justify-between h-10 px-3 rounded-md border border-input bg-muted/40 text-sm">
                            <span><span className="font-medium">{picked.name}</span> <span className="text-muted-foreground">{picked.phone}</span></span>
                            <button type="button" className="text-xs font-semibold text-primary uppercase tracking-wide" onClick={() => setPicked(null)}>Change</button>
                        </div>
                    ) : (
                        <CustomerLookup outletId={outletId} mode="people" excludeId={ownerId} ariaLabel="Search existing customers" placeholder="Search by name or mobile…" onPick={setPicked} />
                    )}
                    <p className="text-xs text-muted-foreground mt-2">A customer who already owes money on their own account can’t be moved here until that balance is settled.</p>
                </ModalSection>
            )}

            <button
                type="button"
                onClick={() => { setMode(mode === 'new' ? 'existing' : 'new'); setError(null); }}
                className="text-sm font-semibold text-primary uppercase tracking-wide hover:text-primary/80 transition-colors text-left"
            >
                {mode === 'new' ? '▶ Link an existing customer instead' : '▶ Add a new patient instead'}
            </button>

            {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
        </ModalShell>
    );
}
