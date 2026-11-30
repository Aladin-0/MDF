/**
 * Settings -> Import from Marg -> "Update bills": Marg's bills, purchases, returns and money entries that MediFlow does not
 * have are added; one that looks like a MediFlow document (same day, party, amount, medicines) is SKIPPED unless the user
 * says add (a quick choice for all of them holds for this import only). Nothing is deleted.
 * Server: apps/inventory/marg_import/books_update.py.
 */
import { API_URL, assertOk, getStoredToken } from '@/lib/apiClient';

export type BillKind = 'new' | 'lookalike' | 'same';
export type BillType = 'sale' | 'sale_return' | 'purchase' | 'purchase_return' | 'receipt' | 'payment' | 'journal' | 'contra';
export type BillUse = 'add' | 'skip';

export interface BillSide { id?: string; number: string; date: string; time?: string; party: string; amount: number; items: string[]; itemCount: number }
export interface BillRow extends BillSide {
    key: string; kind: BillKind; type: BillType; phone?: string; note?: string; gstFiled: boolean;
    mediflow?: BillSide; choice: { use: BillUse } | null; picked: { use: BillUse } | null;
}

export interface BillsSummary {
    counts: Record<BillKind, number>; byType: Record<BillType, Record<BillKind, number>>;
    adds: Record<BillType, number>; money: Record<BillType, number>; changes: number; needChoice: number;
    gstFiledMonths: { month: string; documents: number }[];
}

export const BILL_TYPES: BillType[] = ['sale', 'sale_return', 'purchase', 'purchase_return', 'receipt', 'payment', 'journal', 'contra'];
export const BILL_WORDS: Record<BillType, { one: string; many: string }> = {
    sale: { one: 'Sale bill', many: 'Sale bills' }, sale_return: { one: 'Sale return', many: 'Sale returns' },
    purchase: { one: 'Purchase bill', many: 'Purchase bills' }, purchase_return: { one: 'Purchase return', many: 'Purchase returns' },
    receipt: { one: 'Receipt', many: 'Receipts' }, payment: { one: 'Payment', many: 'Payments' },
    journal: { one: 'Journal', many: 'Journals' }, contra: { one: 'Contra', many: 'Contras' },
};

export type BillTab = BillKind | 'changes';
export const BILL_TABS: { id: BillTab; label: string; hint: string }[] = [
    { id: 'lookalike', label: 'Looks the same', hint: 'MediFlow has a bill of the same day, party, amount and medicines. Skipped unless you say Add.' },
    { id: 'new', label: 'New in Marg', hint: 'MediFlow does not have these: they are added.' },
    { id: 'same', label: 'Already in MediFlow', hint: 'Same number and day: nothing to do.' },
    { id: 'changes', label: 'Will be added', hint: 'Everything the update will add, as you chose it.' },
];

/** "Jun 2026" from "2026-06". */
export function monthWords(ym: string): string {
    const [y, m] = ym.split('-').map(Number);
    const names = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    return y && m ? `${names[m - 1]} ${y}` : ym;
}

/** The GST warning in one sentence ("" when no bill falls in a month that is probably filed). */
export function gstWarning(s: Pick<BillsSummary, 'gstFiledMonths'>): string {
    const months = s.gstFiledMonths ?? [];
    if (!months.length) return '';
    const total = months.reduce((n, m) => n + m.documents, 0);
    const list = months.map((m) => `${monthWords(m.month)} (${m.documents})`).join(', ');
    return `${total} bill(s) you are adding fall in months whose GST return is probably already filed: ${list}. Adding them changes those months' GST figures.`;
}

function authOnly(): HeadersInit {
    const token = getStoredToken();
    return token ? { Authorization: `Bearer ${token}` } : {};
}

export async function fetchBillRows(outletId: string, runId: string, tab: BillTab, type: BillType | '', search: string, page: number) {
    const p = new URLSearchParams({ outletId, kind: tab, type, q: search, page: String(page) });
    const res = await fetch(`${API_URL}/inventory/marg-import/${runId}/stock-rows/?${p}`, { headers: authOnly() });
    await assertOk(res);
    return res.json() as Promise<{ rows: BillRow[]; total: number; page: number; pages: number }>;
}

export async function saveBillChoices(outletId: string, runId: string, body: {
    bulkNew?: Partial<Record<BillType, BillUse>>; bulkLike?: BillUse; clearRows?: boolean; rows?: Record<string, { use: BillUse } | null>;
}) {
    const res = await fetch(`${API_URL}/inventory/marg-import/${runId}/stock-choices/?outletId=${encodeURIComponent(outletId)}`, {
        method: 'POST', headers: { ...authOnly(), 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    await assertOk(res);
    return res.json() as Promise<{ books: BillsSummary; bulkNew: Partial<Record<BillType, BillUse>>; bulkLike: BillUse }>;
}
