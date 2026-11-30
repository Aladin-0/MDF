/**
 * Settings -> Import from Marg -> "Update customers & products": what is NEW in Marg's master file (customers, suppliers,
 * ledgers, products) is added; look-alikes are asked about; details that differ keep MediFlow's unless the user picks
 * Marg's. Balances are never touched, nothing is deleted. Server: apps/inventory/marg_import/master_update.py.
 */
import { API_URL, assertOk, getStoredToken } from '@/lib/apiClient';

export type MasterKind = 'new' | 'lookalike' | 'differ' | 'same';
export type MasterType = 'customer' | 'supplier' | 'ledger' | 'product';
export type MasterUse = 'add' | 'skip' | 'same' | 'keep' | 'marg' | 'fill';

export interface Diff { field: string; label: string; mediflow: string; marg: string }
export interface MasterRow {
    key: string; kind: MasterKind; type: MasterType; name: string; group?: string; why?: string; note?: string;
    opening?: number; openingSide?: 'Dr' | 'Cr'; pack?: string; shared?: boolean;
    marg: Record<string, string>; diffs?: Diff[];
    mediflowId?: string; mediflowName?: string; mediflowGroup?: string; mediflowWhat?: string; mediflowBalance?: number;
    choice: { use: MasterUse } | null; picked: { use: MasterUse } | null;
}

export interface MasterSummary {
    counts: Record<MasterKind, number>; byType: Record<MasterType, Record<MasterKind, number>>;
    adds: Record<MasterType, number>; updates: number; needChoice: number; changes: number;
}

export type MasterTab = MasterKind | 'needs' | 'changes';
export const MASTER_TABS: { id: MasterTab; label: string; hint: string }[] = [
    { id: 'needs', label: 'Needs your choice', hint: 'MediFlow has one that may be the same. Is it the same one, or a new one?' },
    { id: 'new', label: 'New in Marg', hint: 'MediFlow does not have these.' },
    { id: 'differ', label: 'Details differ', hint: 'The same one, but a detail differs. MediFlow\'s is kept unless you choose Marg\'s.' },
    { id: 'same', label: 'Same', hint: 'Nothing to do.' },
    { id: 'changes', label: 'Will change', hint: 'Everything the update will add or change, as you chose it.' },
];

export const TYPE_WORDS: Record<MasterType, { one: string; many: string }> = {
    customer: { one: 'Customer', many: 'Customers' }, supplier: { one: 'Supplier', many: 'Suppliers' },
    ledger: { one: 'Ledger', many: 'Other ledgers' }, product: { one: 'Product', many: 'Products' },
};

export const DIFFER_LABELS: Record<'keep' | 'marg' | 'fill', string> = {
    keep: "Keep MediFlow's", marg: "Use Marg's", fill: "Fill only empty ones",
};

/** The buttons a row offers, in plain words. */
export function masterOptions(row: MasterRow): { use: MasterUse; label: string }[] {
    const what = TYPE_WORDS[row.type].one.toLowerCase();
    switch (row.kind) {
        case 'new': return [{ use: 'add', label: `Add this ${what}` }, { use: 'skip', label: "Don't add" }];
        case 'lookalike': return [{ use: 'same', label: 'Same one (add nothing)' }, { use: 'add', label: `Different: add as new ${what}` }];
        case 'differ': return [{ use: 'keep', label: DIFFER_LABELS.keep }, { use: 'marg', label: DIFFER_LABELS.marg }, { use: 'fill', label: DIFFER_LABELS.fill }];
        default: return [];
    }
}

/** "₹500.00 Dr" for an opening balance; "-" for none. */
export function openingText(amount: number | undefined, side: 'Dr' | 'Cr' | undefined): string {
    if (!amount) return '₹0';
    return `₹${new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(amount)} ${side ?? ''}`.trim();
}

function authOnly(): HeadersInit {
    const token = getStoredToken();
    return token ? { Authorization: `Bearer ${token}` } : {};
}

export async function fetchMasterRows(outletId: string, runId: string, tab: MasterTab, type: MasterType | '', search: string, page: number) {
    const p = new URLSearchParams({ outletId, kind: tab, type, q: search, page: String(page) });
    const res = await fetch(`${API_URL}/inventory/marg-import/${runId}/stock-rows/?${p}`, { headers: authOnly() });
    await assertOk(res);
    return res.json() as Promise<{ rows: MasterRow[]; total: number; page: number; pages: number }>;
}

export async function saveMasterChoices(outletId: string, runId: string, body: {
    bulkNew?: Partial<Record<MasterType, 'add' | 'skip'>>; bulkDiffer?: 'keep' | 'marg' | 'fill'; clearRows?: boolean;
    rows?: Record<string, { use: MasterUse } | null>;
}) {
    const res = await fetch(`${API_URL}/inventory/marg-import/${runId}/stock-choices/?outletId=${encodeURIComponent(outletId)}`, {
        method: 'POST', headers: { ...authOnly(), 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    await assertOk(res);
    return res.json() as Promise<{ master: MasterSummary; bulkNew: Partial<Record<MasterType, 'add' | 'skip'>>; bulkDiffer: 'keep' | 'marg' | 'fill' }>;
}
