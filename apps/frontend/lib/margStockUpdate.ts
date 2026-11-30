/**
 * Settings -> Import from Marg -> "Update stock": bring Marg's stock report into an outlet that already works in
 * MediFlow, deleting nothing. Server: apps/inventory/marg_import/stock_update.py (+ marg_import_views.py).
 *
 * The server compares every batch (same / different / new / looks the same / only in MediFlow) and keeps the user's
 * choices; each choice is saved at once and the server answers the stock totals before / after. "Update stock" then
 * writes only the chosen changes, each as a stock-ledger adjustment "Update from Marg".
 */
import { API_URL, assertOk, getStoredToken } from '@/lib/apiClient';
import { packsText } from '@/lib/stockLedger';

export type RowKind = 'different' | 'new' | 'lookalike' | 'only_mediflow' | 'same';
export type Use = 'keep' | 'marg' | 'own' | 'add' | 'skip' | 'zero' | 'same_keep' | 'same_marg';
export type Bulk = 'keep' | 'marg' | 'marg_if_zero';
export type BulkNeeds = 'keep' | 'same_marg' | 'add';

export interface Pack { size: number; unit: string; type: string; loose: boolean }
export interface RowChoice { use: Use; units?: number; mrp?: number }

export interface StockRow {
    key: string; kind: RowKind; product: string; batch: string; expiry: string | null; newProduct: boolean;
    margUnits: number | null; margPack: Pack | null; margMrp?: number; mrpMissing?: boolean; margFits?: boolean; unclear?: boolean; note?: string;
    batchId?: string; mediflowBatch?: string; mediflowUnits?: number; mediflowPack?: Pack; active?: boolean;
    choice: RowChoice | null; picked: RowChoice | null;
}

export interface StockTotals { batches: number; packs: number; cost: number; mrp: number; products: number }
export interface StockSummary {
    counts: Record<RowKind, number>; changes: number; needChoice: number; addedWithoutMrp: number;
    now: StockTotals; after: StockTotals;
}

export interface RowsPage { rows: StockRow[]; total: number; page: number; pages: number }

/** The tabs of the list, in the order a shop owner works through them. "changes" = what the update will do. */
export type Tab = RowKind | 'changes' | 'needs';
export const TABS: { id: Tab; label: string; hint: string }[] = [
    { id: 'needs', label: 'Needs your choice', hint: 'Decide these first: the batch may be the same one, or Marg\'s count is not certain.' },
    { id: 'lookalike', label: 'Looks the same', hint: 'Marg and MediFlow write the batch number differently. Is it the same batch?' },
    { id: 'different', label: 'Different', hint: 'Both have the batch, the stock differs.' },
    { id: 'new', label: 'New in Marg', hint: 'Only Marg has these batches.' },
    { id: 'only_mediflow', label: 'Only in MediFlow', hint: 'Marg does not have these batches.' },
    { id: 'same', label: 'Same', hint: 'Nothing to do: both say the same.' },
    { id: 'changes', label: 'Will change', hint: 'Everything the update will change, as you chose it.' },
];

export const BULK_LABELS: Record<Bulk, string> = {
    keep: "Keep MediFlow's", marg: "Use Marg's", marg_if_zero: "Use Marg's only where MediFlow has 0",
};

/** "2 strips + 5 tablets", in the batch's own words (the same words as the stock ledger). */
export function unitsText(units: number | null | undefined, pack: Pack | null | undefined): string {
    if (units === null || units === undefined) return '-';
    if (!pack) return String(units);
    const size = pack.size > 0 ? pack.size : 1;
    return packsText(units / size, { pack_size: size, pack_type: pack.type, pack_unit: pack.unit });
}

/** The pack the row's quantity is counted in: MediFlow's batch, or Marg's for a batch only Marg has. */
export function packOf(row: StockRow): Pack {
    return (row.kind === 'new' ? row.margPack : row.mediflowPack ?? row.margPack) ?? { size: 1, unit: 'unit', type: 'piece', loose: false };
}

/** The buttons a row offers, in plain words with the quantity each one leaves. */
export function optionsOf(row: StockRow): { use: Use; label: string }[] {
    const mf = unitsText(row.mediflowUnits, row.mediflowPack);
    const mg = unitsText(row.margUnits, row.kind === 'new' ? row.margPack : row.mediflowPack ?? row.margPack);
    switch (row.kind) {
        case 'different':
            return [
                { use: 'keep', label: `Keep MediFlow's (${mf})` },
                ...(row.margFits === false ? [] : [{ use: 'marg' as Use, label: `Use Marg's (${mg})` }]),
                { use: 'own', label: 'Type the count' },
            ];
        case 'new':
            return [...(row.unclear ? [] : [{ use: 'add' as Use, label: `Add (${mg})` }]), { use: 'skip', label: "Don't add" }, { use: 'own', label: 'Add with my count' }];
        case 'lookalike':
            return [
                { use: 'same_keep', label: `Same batch, keep ${mf}` },
                ...(row.margFits === false ? [] : [{ use: 'same_marg' as Use, label: `Same batch, make it ${mg}` }]),
                ...(row.unclear ? [] : [{ use: 'add' as Use, label: 'Different batch, add it' }]),
            ];
        case 'only_mediflow':
            return [{ use: 'keep', label: `Keep (${mf})` }, { use: 'zero', label: 'Set to 0' }, { use: 'own', label: 'Type the count' }];
        default:
            return [];
    }
}

/** Whole packs + loose units typed by the user -> units; refuses loose units on a pack that is sold whole. */
export function typedUnits(packs: string, loose: string, pack: Pack): { units?: number; error?: string } {
    const p = packs.trim() === '' ? 0 : Number(packs);
    const l = loose.trim() === '' ? 0 : Number(loose);
    if (!Number.isInteger(p) || !Number.isInteger(l) || p < 0 || l < 0) return { error: 'Whole numbers, 0 or more.' };
    if (l > 0 && !pack.loose) return { error: `This ${pack.type || 'pack'} is sold whole only.` };
    if (l >= pack.size && pack.size > 1) return { error: `Loose must be less than ${pack.size}.` };
    return { units: p * pack.size + l };
}

// ── the API ─────────────────────────────────────────────────────────────────────────────────────────────────────

function authOnly(): HeadersInit {
    const token = getStoredToken();
    return token ? { Authorization: `Bearer ${token}` } : {};
}
const q = (outletId: string) => `outletId=${encodeURIComponent(outletId)}`;

export async function fetchStockRows(outletId: string, runId: string, tab: Tab, search: string, page: number): Promise<RowsPage> {
    const p = new URLSearchParams({ outletId, kind: tab, q: search, page: String(page) });
    const res = await fetch(`${API_URL}/inventory/marg-import/${runId}/stock-rows/?${p}`, { headers: authOnly() });
    await assertOk(res);
    return res.json();
}

/** Save choices (one row, several rows, or a quick button); the server answers the new totals. */
export async function saveStockChoices(outletId: string, runId: string, body: {
    bulk?: Bulk; bulkNeeds?: BulkNeeds; clearRows?: boolean; rows?: Record<string, RowChoice | null>;
}): Promise<{ stock: StockSummary; bulk: Bulk }> {
    const res = await fetch(`${API_URL}/inventory/marg-import/${runId}/stock-choices/?${q(outletId)}`, {
        method: 'POST', headers: { ...authOnly(), 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    await assertOk(res);
    return res.json();
}
