'use client';

import { useState, useEffect } from 'react';
import { User, MapPin, CreditCard, Heart, X, Save, Building2, ChevronDown } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Separator } from '@/components/ui/separator';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Switch } from '@/components/ui/switch';
import { useToast } from '@/hooks/use-toast';
import { useCreateCustomer, useUpdateCustomer } from '@/hooks/useCustomers';
import { useOutletId } from '@/hooks/useOutletId';
import { buildCustomerPayload } from '@/utils/payloadBuilders';
import { Customer, INDIAN_STATES } from '@/types';
import { cn } from '@/lib/utils';
import { FamilyFields, FamilyFormValues } from './FamilyFields';
import { apiErrorMessage } from '@/lib/apiError';

// ─── Types ────────────────────────────────────────────────────────────────────

type FormState = {
    name: string;
    phone: string;
    address: string;
    city: string;
    state: string;
    pincode: string;
    dob: string;
    gstin: string;
    isChronic: boolean;
    creditLimit: string;
    fixedDiscount: string;
    dlNo20b: string;
    dlNo21b: string;
    dlExpiry: string;
} & FamilyFormValues;

type FieldErrors = Partial<Record<keyof FormState, string>>;

const defaultForm = (): FormState => ({
    name: '',
    phone: '',
    address: '',
    city: '',
    state: 'Maharashtra',
    pincode: '',
    dob: '',
    gstin: '',
    isChronic: false,
    creditLimit: '0',
    fixedDiscount: '0',
    dlNo20b: '',
    dlNo21b: '',
    dlExpiry: '',
    gender: '',
    relationship: '',
    isFamilyAccount: false,
    accountHolderId: '',
    accountHolderName: '',
    accountMode: 'own',
});

// ─── Validation ───────────────────────────────────────────────────────────────

/**
 * `savedPhone` is the number an existing customer already has. It is accepted as it is: customers brought over from the
 * old software carry landline, 11-digit or blank numbers, and re-checking that number on every save meant nothing else
 * on such a record (address, GSTIN, licence) could be corrected. A number that is typed or changed must be a mobile.
 */
export function validate(form: FormState, savedPhone?: string | null): FieldErrors {
    const errors: FieldErrors = {};

    if (!form.name.trim()) errors.name = 'Name is required';

    const phone = form.phone.trim();
    const untouched = savedPhone != null && phone === savedPhone.trim();
    if (!untouched) {
        if (!phone) {
            errors.phone = 'Phone is required';
        } else if (!/^[6-9]\d{9}$/.test(phone)) {
            errors.phone = 'Enter a valid 10-digit Indian mobile number';
        }
    }

    if (form.gstin.trim() && !/^\d{2}[A-Z]{5}\d{4}[A-Z]{1}[1-9A-Z]{1}Z[0-9A-Z]{1}$/.test(form.gstin.trim().toUpperCase())) {
        errors.gstin = 'Invalid GSTIN format (e.g. 27AABCA1234A1Z5)';
    }

    if (form.accountMode === 'join' && !form.accountHolderId) errors.accountHolderId = 'Choose whose account this person bills under, or pick "Own account".';

    const cl = parseFloat(form.creditLimit);
    if (isNaN(cl) || cl < 0) errors.creditLimit = 'Must be 0 or more';

    const fd = parseFloat(form.fixedDiscount);
    if (isNaN(fd) || fd < 0 || fd > 100) errors.fixedDiscount = 'Must be between 0 and 100';

    return errors;
}

// ─── Inner form ───────────────────────────────────────────────────────────────

function dobToAge(dobStr: string): string {
    if (!dobStr) return '';
    const d = new Date(dobStr);
    if (isNaN(d.getTime())) return '';
    const today = new Date();
    let age = today.getFullYear() - d.getFullYear();
    const m = today.getMonth() - d.getMonth();
    if (m < 0 || (m === 0 && today.getDate() < d.getDate())) age--;
    return age >= 0 && age <= 120 ? String(age) : '';
}

function ageToDob(ageStr: string): string {
    const yrs = parseInt(ageStr, 10);
    if (!Number.isFinite(yrs) || yrs <= 0 || yrs > 120) return '';
    const now = new Date();
    const y = now.getFullYear() - yrs;
    const m = String(now.getMonth() + 1).padStart(2, '0');
    const d = String(now.getDate()).padStart(2, '0');
    return `${y}-${m}-${d}`;
}

function CustomerFormFields({
    form,
    errors,
    onChange,
    onPatch,
    outletId,
    isEditing,
    isMember,
    onToggleChronic,
    isSaving,
    onSave,
    onCancel,
    title,
}: {
    form: FormState;
    errors: FieldErrors;
    onChange: (field: keyof FormState, value: string) => void;
    onPatch: (patch: Partial<FormState>) => void;
    outletId: string;
    isEditing: boolean;
    isMember: boolean;
    onToggleChronic: (val: boolean) => void;
    isSaving: boolean;
    onSave: () => void;
    onCancel: () => void;
    title: string;
}) {
    const hasB2b = !!(form.gstin.trim() || form.dlNo20b.trim() || form.dlNo21b.trim() || form.dlExpiry.trim());
    const [b2bOpen, setB2bOpen] = useState(hasB2b);
    useEffect(() => {
        if (hasB2b) setB2bOpen(true);
    }, [hasB2b]);

    const ageVal = dobToAge(form.dob);

    return (
        <Card className="border-blue-200 shadow-lg flex flex-col max-h-[90vh] overflow-hidden bg-white">
            <CardHeader className="pb-3.5 pt-4 px-4 sm:px-6 border-b border-slate-100 shrink-0 bg-white">
                <div className="flex items-center justify-between">
                    <div className="flex items-center gap-3">
                        <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary/10 text-primary">
                            <User className="h-4 w-4" />
                        </div>
                        <CardTitle className="text-base">{title}</CardTitle>
                    </div>
                    <Button
                        variant="ghost"
                        size="icon"
                        className="h-9 w-9 sm:h-7 sm:w-7 text-slate-400 hover:text-slate-600"
                        onClick={onCancel}
                        disabled={isSaving}
                        aria-label="Close"
                    >
                        <X className="h-4 w-4" />
                    </Button>
                </div>
            </CardHeader>

            <CardContent className="flex-1 min-h-0 overflow-y-auto px-4 sm:px-6 py-4 space-y-5">
                {/* Balanced 2-column layout: Basic + Credit on left, Family + Address + collapsible B2B on right */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-x-8 gap-y-5">
                    <div className="space-y-5 min-w-0">
                        {/* Basic Info */}
                        <div className="space-y-3">
                            <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">Basic Info</p>

                            <div className="space-y-1.5">
                                <Label className="text-sm">Name <span className="text-red-500">*</span></Label>
                                <Input
                                    autoFocus
                                    value={form.name}
                                    onChange={(e) => onChange('name', e.target.value)}
                                    placeholder="e.g. Ramesh Patel"
                                    className={cn(errors.name && 'border-red-400')}
                                />
                                {errors.name && <p className="text-xs text-red-500">{errors.name}</p>}
                            </div>

                            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                                <div className="space-y-1.5">
                                    <Label className="text-sm">Phone <span className="text-red-500">*</span></Label>
                                    <Input
                                        type="tel"
                                        value={form.phone}
                                        onChange={(e) => onChange('phone', e.target.value.replace(/\D/g, '').slice(0, 10))}
                                        placeholder="98765 43210"
                                        maxLength={10}
                                        className={cn(errors.phone && 'border-red-400')}
                                    />
                                    {errors.phone && <p className="text-xs text-red-500">{errors.phone}</p>}
                                </div>
                                <div className="grid grid-cols-2 gap-2">
                                    <div className="space-y-1.5">
                                        <Label className="text-sm">Age (yrs)</Label>
                                        <Input
                                            aria-label="Age"
                                            inputMode="numeric"
                                            value={ageVal}
                                            onChange={(e) => {
                                                const digits = e.target.value.replace(/\D/g, '').slice(0, 3);
                                                onChange('dob', ageToDob(digits));
                                            }}
                                            placeholder="45"
                                        />
                                    </div>
                                    <div className="space-y-1.5">
                                        <Label className="text-sm">DOB</Label>
                                        <Input
                                            aria-label="Date of Birth"
                                            type="date"
                                            value={form.dob}
                                            onChange={(e) => onChange('dob', e.target.value)}
                                            className="px-2 text-xs"
                                        />
                                    </div>
                                </div>
                            </div>

                            <div className="flex items-center justify-between rounded-lg border px-3.5 py-2.5">
                                <div className="flex items-center gap-2">
                                    <Heart className="w-4 h-4 text-purple-500" />
                                    <div>
                                        <p className="text-sm font-medium leading-tight">Chronic Patient</p>
                                        <p className="text-xs text-muted-foreground">On regular medicines</p>
                                    </div>
                                </div>
                                <Switch
                                    checked={form.isChronic}
                                    onCheckedChange={onToggleChronic}
                                />
                            </div>
                        </div>

                        {/* Credit Settings */}
                        {!(isMember || form.accountMode === 'join') && (
                            <>
                                <Separator />
                                <div className="space-y-3">
                                    <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">
                                        <CreditCard className="w-3 h-3 inline mr-1" />Credit Settings
                                    </p>

                                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                                        <div className="space-y-1.5">
                                            <Label className="text-sm">Credit Limit (₹)</Label>
                                            <Input
                                                type="number"
                                                min={0}
                                                step={500}
                                                value={form.creditLimit}
                                                onChange={(e) => onChange('creditLimit', e.target.value)}
                                                placeholder="0"
                                                className={cn(errors.creditLimit && 'border-red-400')}
                                            />
                                            {errors.creditLimit && <p className="text-xs text-red-500">{errors.creditLimit}</p>}
                                        </div>
                                        <div className="space-y-1.5">
                                            <Label className="text-sm">Fixed Discount (%)</Label>
                                            <Input
                                                type="number"
                                                min={0}
                                                max={100}
                                                step={0.5}
                                                value={form.fixedDiscount}
                                                onChange={(e) => onChange('fixedDiscount', e.target.value)}
                                                placeholder="0"
                                                className={cn(errors.fixedDiscount && 'border-red-400')}
                                            />
                                            {errors.fixedDiscount && <p className="text-xs text-red-500">{errors.fixedDiscount}</p>}
                                        </div>
                                    </div>
                                </div>
                            </>
                        )}
                    </div>

                    <div className="space-y-5 min-w-0">
                        <FamilyFields values={form} onPatch={onPatch} outletId={outletId} personName={form.name} isEditing={isEditing} isMember={isMember} error={errors.accountHolderId} />

                        <Separator />

                        {/* Address */}
                        <div className="space-y-3">
                            <p className="text-xs font-semibold uppercase tracking-wide text-slate-400">
                                <MapPin className="w-3 h-3 inline mr-1" />Address
                            </p>

                            <div className="space-y-1.5">
                                <Label className="text-sm">Street / Area</Label>
                                <Input
                                    value={form.address}
                                    onChange={(e) => onChange('address', e.target.value)}
                                    placeholder="Street, Colony, Area..."
                                />
                            </div>

                            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                                <div className="space-y-1.5">
                                    <Label className="text-sm">City</Label>
                                    <Input
                                        value={form.city}
                                        onChange={(e) => onChange('city', e.target.value)}
                                        placeholder="City"
                                    />
                                </div>
                                <div className="space-y-1.5">
                                    <Label className="text-sm">PIN Code</Label>
                                    <Input
                                        value={form.pincode}
                                        onChange={(e) => onChange('pincode', e.target.value.replace(/\D/g, '').slice(0, 6))}
                                        placeholder="PIN"
                                        maxLength={6}
                                    />
                                </div>
                                <div className="space-y-1.5">
                                    <Label className="text-sm">State</Label>
                                    <Select value={form.state} onValueChange={(v) => onChange('state', v)}>
                                        <SelectTrigger>
                                            <SelectValue placeholder="State" />
                                        </SelectTrigger>
                                        <SelectContent>
                                            {INDIAN_STATES.map((s) => (
                                                <SelectItem key={s.code} value={s.name}>{s.name}</SelectItem>
                                            ))}
                                        </SelectContent>
                                    </Select>
                                </div>
                            </div>
                        </div>

                        {/* Collapsible Business / B2B License Details */}
                        <div className="rounded-lg border border-slate-200 overflow-hidden">
                            <button
                                type="button"
                                onClick={() => setB2bOpen((v) => !v)}
                                className="w-full flex items-center justify-between px-3.5 py-2.5 bg-slate-50/70 hover:bg-slate-100/70 text-left transition-colors"
                            >
                                <span className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-slate-600">
                                    <Building2 className="w-3.5 h-3.5 text-slate-500" />
                                    Business / Wholesale (GSTIN &amp; DL)
                                </span>
                                <ChevronDown className={cn('w-4 h-4 text-slate-400 transition-transform', b2bOpen && 'rotate-180')} />
                            </button>
                            {b2bOpen && (
                                <div className="p-3.5 space-y-3 border-t border-slate-200 bg-white">
                                    <div className="space-y-1.5">
                                        <Label className="text-sm">GSTIN</Label>
                                        <Input
                                            value={form.gstin}
                                            onChange={(e) => onChange('gstin', e.target.value.toUpperCase().slice(0, 15))}
                                            placeholder="27AABCA1234A1Z5"
                                            className={cn('font-mono text-xs', errors.gstin && 'border-red-400')}
                                            maxLength={15}
                                        />
                                        {errors.gstin && <p className="text-xs text-red-500">{errors.gstin}</p>}
                                    </div>

                                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                                        <div className="space-y-1.5">
                                            <Label className="text-sm">DL No. 20B</Label>
                                            <Input
                                                value={form.dlNo20b}
                                                onChange={(e) => onChange('dlNo20b', e.target.value)}
                                                placeholder="MH-MZ3-12345"
                                            />
                                        </div>
                                        <div className="space-y-1.5">
                                            <Label className="text-sm">DL No. 21B</Label>
                                            <Input
                                                value={form.dlNo21b}
                                                onChange={(e) => onChange('dlNo21b', e.target.value)}
                                                placeholder="MH-MZ3-67890"
                                            />
                                        </div>
                                        <div className="space-y-1.5">
                                            <Label className="text-sm">DL Expiry</Label>
                                            <Input
                                                type="date"
                                                value={form.dlExpiry}
                                                onChange={(e) => onChange('dlExpiry', e.target.value)}
                                                className="px-2 text-xs"
                                            />
                                        </div>
                                    </div>
                                </div>
                            )}
                        </div>
                    </div>
                </div>
            </CardContent>

            {/* Sticky Actions Footer */}
            <div className="shrink-0 px-4 sm:px-6 py-3 bg-slate-50/80 border-t border-slate-100 flex flex-col-reverse sm:flex-row sm:justify-end gap-2">
                <Button variant="outline" className="sm:min-w-[120px]" onClick={onCancel} disabled={isSaving}>
                    Cancel
                </Button>
                <Button className="sm:min-w-[160px]" onClick={onSave} disabled={isSaving}>
                    {isSaving ? (
                        <span className="flex items-center gap-2">
                            <span className="h-3.5 w-3.5 rounded-full border-2 border-white border-t-transparent animate-spin" />
                            Saving...
                        </span>
                    ) : (
                        <span className="flex items-center gap-2">
                            <Save className="h-3.5 w-3.5" />
                            Save Customer
                        </span>
                    )}
                </Button>
            </div>
        </Card>
    );
}

// ─── Public Sheet wrapper ─────────────────────────────────────────────────────

interface CustomerFormProps {
    open: boolean;
    onClose: () => void;
    customer?: Customer | null;
    /** Called with the customer as the server saved it (billing uses it to refresh the bill on screen). */
    onSaved?: (saved: Customer) => void;
}

export default function CustomerForm({ open, onClose, customer, onSaved }: CustomerFormProps) {
    const { toast } = useToast();
    const outletId = useOutletId();
    const createMutation = useCreateCustomer();
    const updateMutation = useUpdateCustomer(customer?.id ?? '');

    const [form, setForm] = useState<FormState>(defaultForm());
    const [errors, setErrors] = useState<FieldErrors>({});

    // Pre-fill form when editing
    useEffect(() => {
        if (open) {
            if (customer) {
                // Build full address from address field (may contain city/state inline)
                setForm({
                    name: customer.name,
                    phone: customer.phone ?? '',
                    address: customer.address ?? '',
                    city: '',
                    // no state name on record: show the one its GST state code stands for, not a blanket default
                    state: customer.state || INDIAN_STATES.find((s) => s.code === customer.stateCode)?.name || 'Maharashtra',
                    pincode: '',
                    dob: customer.dob ?? '',
                    gstin: customer.gstin ?? '',
                    isChronic: customer.isChronic,
                    creditLimit: String(customer.creditLimit),
                    fixedDiscount: String(customer.fixedDiscount),
                    dlNo20b: customer.dlNo20b ?? '',
                    dlNo21b: customer.dlNo21b ?? '',
                    dlExpiry: (customer as any).dlExpiry ?? '',
                    gender: customer.gender ?? '',
                    relationship: customer.relationship ?? '',
                    isFamilyAccount: !!customer.isFamilyAccount,
                    accountHolderId: customer.accountId ?? '',
                    accountHolderName: customer.accountName ?? '',
                    accountMode: customer.isFamilyMember ? 'join' : customer.isSharedAccountRecord ? 'shared' : 'own',
                });
            } else {
                setForm(defaultForm());
            }
            setErrors({});
        }
    }, [open, customer]);

    const onChange = (field: keyof FormState, value: string) => {
        setForm((p) => ({ ...p, [field]: value }));
        if (errors[field]) setErrors((p) => ({ ...p, [field]: undefined }));
    };

    const onPatch = (patch: Partial<FormState>) => setForm((p) => ({ ...p, ...patch }));

    const onToggleChronic = (val: boolean) => {
        setForm((p) => ({ ...p, isChronic: val }));
    };

    const buildAddress = () => {
        // A saved address already holds everything (the box shows it whole). Only a NEW customer gets the state added:
        // adding it on every edit grew the address by ", Maharashtra" each time it was saved.
        const parts = [form.address, form.city, customer ? '' : form.state, form.pincode].map((p) => p.trim()).filter(Boolean);
        return parts.join(', ') || null;
    };

    const handleSave = async () => {
        const errs = validate(form, customer ? customer.phone ?? '' : null);
        if (Object.keys(errs).length > 0) {
            setErrors(errs);
            return;
        }

        const payload = buildCustomerPayload(outletId, form, buildAddress);

        try {
            let saved: Customer;
            if (customer) {
                saved = await updateMutation.mutateAsync(payload);
                toast({ title: 'Customer updated' });
            } else {
                saved = await createMutation.mutateAsync(payload);
                toast({ title: 'Customer added' });
            }
            onSaved?.(saved);
            onClose();
        } catch (err: unknown) {
            // axios keeps the server's reason in response.data.detail (its own message is just "status code 400")
            const msg = (err as any)?.response?.data?.detail ?? apiErrorMessage(err);
            toast({ variant: 'destructive', title: 'Error', description: msg });
        }
    };

    const isSaving = createMutation.isPending || updateMutation.isPending;

    return (
        // A centred popup (it used to slide in as a side panel)
        <Dialog open={open} onOpenChange={(v) => !v && onClose()}>
            <DialogContent hideClose className="w-[calc(100vw-1rem)] sm:w-[calc(100vw-3rem)] max-w-4xl max-h-[92vh] p-0 gap-0 border-0 bg-transparent shadow-none overflow-hidden">
                <DialogHeader className="sr-only">
                    <DialogTitle>{customer ? 'Edit Customer' : 'Add Customer'}</DialogTitle>
                </DialogHeader>
                <CustomerFormFields
                    form={form}
                    errors={errors}
                    onChange={onChange}
                    onPatch={onPatch}
                    outletId={outletId}
                    isEditing={!!customer}
                    isMember={!!customer?.isFamilyMember}
                    onToggleChronic={onToggleChronic}
                    isSaving={isSaving}
                    onSave={handleSave}
                    onCancel={onClose}
                    title={customer ? 'Edit Customer' : 'Add Customer'}
                />
            </DialogContent>
        </Dialog>
    );
}
