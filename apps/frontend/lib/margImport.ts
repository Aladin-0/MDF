/**
 * Settings -> Import from Marg: the API and the pure helpers the screen uses.
 *
 * Server: apps/inventory/marg_import_views.py (super admin only, permission `import_marg_data`).
 * The flow: upload Marg's files (all three, or some: see `uploadPlan`) -> the server CHECKS them (loads everything,
 * measures it, rolls it back) -> the user reviews the preview (Marg vs MediFlow now), the problem lists and the
 * differences, corrects values and chooses what to keep (saved, then checked again) -> types the outlet's name +
 * password -> IMPORT (the same load, kept). Both steps run in the background; the screen polls the run.
 */
import { API_URL, assertOk, getStoredToken } from '@/lib/apiClient';

export type RunStatus = 'queued' | 'checking' | 'checked' | 'importing' | 'done' | 'failed';

export interface Snapshot {
    productsInStock: number; batches: number; batchesWithSupplier?: number; stockPacks: number;
    stockValueLanding: number; stockValuePurchase: number; stockValueMrp: number; openingStock: number;
    customers: number; creditCustomers: number; suppliers: number; ledgers: number;
    saleBills: number; salesTotal: number; gstCollected: number; saleReturns: number; saleReturnsTotal: number;
    purchases: number; purchasesTotal: number; vouchers: number;
    customerDues: number; supplierDues: number; cashAndBank: number;
    plSales?: number; plPurchases?: number; plClosingStock?: number; plGrossProfit?: number; plNetProfit?: number;
}

export interface IssueRow { product: string; batch: string; detail: string; suggest?: number; packSize?: number }
export interface IssueGroup { label: string; count: number; blocksBilling: boolean; rows: IssueRow[] }
export interface FixGroup { label: string; count: number; amount: number }

export interface Problems {
    issues: Record<string, IssueGroup>;
    fixes: Record<string, FixGroup>;
    questions: number;
    notes: string[];
    batchesWithoutSupplier: number;
    differences?: Record<string, DifferenceGroup>;
    filled?: Record<string, number>;
    shorterBooks?: ShorterBooks | null;
    fillForced?: boolean;
    sizeChanges?: number;     // products whose pack size Marg changes (shown, not a choice)
}

export interface DifferenceGroup { label: string; count: number; unchosen: number; useMediflow: number }
export interface ShorterBooks { nowBills: number; nowFrom: string | null; margBills: number; margFrom: string | null }

export type ImportMode = 'full' | 'stock' | 'books' | 'update_stock' | 'update_master' | 'update_books';

export interface Preview {
    company: string; stockDate: string | null; period: { from: string; to: string };
    mode?: ImportMode; modeWords?: string; reused?: Partial<Record<FileKind, string>>;
    now: Snapshot; marg: Snapshot; locked: string; problems: Problems;
    // a stock update (mode 'update_stock') carries these instead of now / marg / problems
    stock?: import('@/lib/margStockUpdate').StockSummary; notes?: string[];
    master?: import('@/lib/margMasterUpdate').MasterSummary;
    books?: import('@/lib/margBooksUpdate').BillsSummary;
    result?: { changed: number; added: number; productsCreated: number; stockNow: import('@/lib/margStockUpdate').StockTotals };
}

/** Where MediFlow and Marg disagree: which side to load. Unset = the loader's own rule (see DEFAULT_USE). */
export type Use = 'mediflow' | 'marg' | 'each';
export type ChoiceField = 'hsn' | 'gst' | 'label' | 'manufacturer' | 'mrp';
export const DEFAULT_USE: Record<ChoiceField, 'mediflow' | 'marg'> = {
    hsn: 'marg', gst: 'marg', label: 'marg', manufacturer: 'mediflow', mrp: 'marg',
};

/** A value corrected on the screen (the same answers the shop's Excel form gives). */
export interface Edit {
    kind: string; product: string; batch: string;
    mrp?: number; cost?: number; loose?: number; stock?: number; hsn?: string; gst?: number;
}

export interface SavedChoices { use: Partial<Record<ChoiceField, Use>>; fillBlanks: boolean; edits: Edit[]; picks: number; bulk?: string }

export interface DifferenceRow {
    field: ChoiceField | 'size'; key: string; product: string; batch: string; mediflow: string; marg: string;
    use: 'mediflow' | 'marg'; chosen: boolean; picked: 'mediflow' | 'marg' | null;
}

export interface RowPick { use: 'mediflow' | 'marg' | null; mediflow: string; marg: string }

export interface ImportRun {
    id: string; status: RunStatus; statusLabel: string; error: string;
    company: string; stockDate: string | null; createdAt: string; createdBy: string;
    checkedAt: string | null; appliedAt: string | null; appliedBy: string;
    mode?: ImportMode; modeWords?: string;
    progress?: string; preview?: Preview | null; hasAnswers?: boolean;
    reused?: Partial<Record<FileKind, string>>; choices?: SavedChoices;
    files?: { shop: boolean; accountant: boolean; report: boolean };
}

export interface ImportState {
    outlet: { id: string; name: string };
    locked: string; linkedCompany: string; busy: boolean;
    kept?: Partial<Record<'master' | 'stock', { id: string; date: string }>>;
    lastImport: ImportRun | null; runs: ImportRun[];
}

export type FileKind = 'master' | 'daybook' | 'stock';
export type DownloadKind = 'shop' | 'accountant' | 'report';

export const FILE_HELP: Record<FileKind, { label: string; hint: string; accept: string }> = {
    master: { label: 'Master file', hint: 'Marg: All Masters export (.xml)', accept: '.xml,.zip,.gz' },
    daybook: { label: 'Daybook file', hint: 'Marg: Daybook export (.xml)', accept: '.xml,.zip,.gz' },
    stock: { label: 'Stock report', hint: 'Marg: Stock report, batch-wise (.xls)', accept: '.xls,.gz' },
};

/** The run is still being worked on by the server: keep polling. */
export function isRunning(status: RunStatus | undefined): boolean {
    return status === 'queued' || status === 'checking' || status === 'importing';
}

/**
 * What uploading these files would do, before sending them (the server decides the same way and has the last word):
 *   stock (+ master) -> only the stock; daybook (+ master) -> customers, ledgers and bills; master alone -> refused.
 */
export function uploadPlan(chosen: Iterable<FileKind>, kept: ImportState['kept'] = {}): { ok: boolean; mode?: ImportMode; words: string } {
    const has = new Set(chosen);
    if (!has.size) return { ok: false, words: 'Choose the files you want to import.' };
    if (!has.has('daybook')) {
        if (!has.has('stock')) return { ok: false, words: 'The master file alone changes nothing. Add the stock report (stock only) or the daybook.' };
        const from = has.has('master') ? ' Pack sizes, HSN and GST come from this master file.'
            : kept?.master ? ` Pack sizes, HSN and GST come from the last import's master file (${formatDay(kept.master.date)}).`
                : ' Without a master file, pack sizes, HSN and GST come from MediFlow\'s products. Add the master file for Marg\'s.';
        return { ok: true, mode: 'stock', words: `Only the stock will be replaced. Customers, ledgers and bills stay as they are.${from}` };
    }
    const masterNote = has.has('master') ? '' : ` Marg's ledgers are taken from the last import (${formatDay(kept?.master?.date)}).`;
    if (!has.has('master') && !kept?.master) {
        return { ok: false, words: 'The daybook needs the master file too (this outlet has no earlier import to take it from).' };
    }
    if (has.has('stock')) return { ok: true, mode: 'full', words: `Everything will be replaced: stock, customers, suppliers, ledgers and bills.${masterNote}` };
    if (!kept?.stock) return { ok: false, words: 'Import the stock report first (or all three files together): the bills need its items.' };
    return { ok: true, mode: 'books', words: `Customers, suppliers, ledgers and bills will be replaced; the stock stays.${masterNote}` };
}

/** Which values a problem row can be corrected with on the screen. */
export const EDIT_FIELDS: Record<string, (keyof Edit)[]> = {
    mrp_missing: ['mrp'], cost_above_mrp: ['cost', 'mrp'], cost_per_piece: ['cost'],
    qty_unclear: ['loose'], negative_stock: ['stock'], tax_missing: ['hsn', 'gst'],
};
export const EDIT_LABELS: Partial<Record<keyof Edit, string>> = {
    mrp: 'MRP ₹', cost: 'Cost of 1 pack ₹', loose: 'Loose pieces', stock: 'Packs counted', hsn: 'HSN', gst: 'GST %',
};

export const editKey = (e: Pick<Edit, 'kind' | 'product' | 'batch'>) => `${e.kind}|${e.product}|${e.batch}`;

/** One edit per row: the newer replaces the older; an edit with no value left is dropped. */
export function mergeEdits(edits: Edit[], change: Edit): Edit[] {
    const rest = edits.filter((e) => editKey(e) !== editKey(change));
    const values = (Object.keys(EDIT_LABELS) as (keyof Edit)[]).some((k) => change[k] !== undefined && change[k] !== null && String(change[k]) !== '');
    return values ? [...rest, change] : rest;
}

/** The screen holds choices or corrections the last check did not use: they must be saved (and checked) first. */
export function choicesChanged(saved: SavedChoices | undefined, use: Partial<Record<ChoiceField, Use>>, fillBlanks: boolean,
    edits: Edit[], picks: Record<string, Record<string, RowPick>>): boolean {
    const s = saved ?? { use: {}, fillBlanks: false, edits: [], picks: 0 };
    const sameUse = JSON.stringify(sortObj(s.use)) === JSON.stringify(sortObj(use));
    const sameEdits = JSON.stringify([...s.edits].map(stripEdit).sort(byKey)) === JSON.stringify([...edits].map(stripEdit).sort(byKey));
    const anyPick = Object.values(picks).some((rows) => Object.keys(rows).length > 0);
    return !sameUse || s.fillBlanks !== fillBlanks || !sameEdits || anyPick;
}
const sortObj = (o: object) => Object.fromEntries(Object.entries(o).filter(([, v]) => v).sort(([a], [b]) => a.localeCompare(b)));
const stripEdit = (e: Edit) => sortObj(e);
const byKey = (a: object, b: object) => JSON.stringify(a).localeCompare(JSON.stringify(b));

const CHECK_VALID_MS = 24 * 60 * 60 * 1000;      // the server refuses to import a check older than a day

/**
 * The run to show again when the screen opens: only the NEWEST one. A finished import or a failure is shown with its
 * result; a check only while it can still be imported (made after the last import, less than a day old).
 */
export function resumableRun(s: Pick<ImportState, 'runs' | 'lastImport'>, now: number = Date.now()): ImportRun | null {
    const newest = s.runs[0];
    if (!newest) return null;
    if (newest.status !== 'checked') return newest;
    if (!newest.checkedAt || now - new Date(newest.checkedAt).getTime() > CHECK_VALID_MS) return null;
    const last = s.lastImport?.appliedAt;
    if (last && new Date(newest.createdAt).getTime() <= new Date(last).getTime()) return null;
    return newest;
}

/** Items that cannot be billed until fixed (missing MRP, cost above MRP): importing them needs a tick. */
export function blockingIssueCount(p: Problems | undefined | null): number {
    if (!p) return 0;
    return Object.values(p.issues).filter((g) => g.blocksBilling).reduce((n, g) => n + g.count, 0);
}

export interface CompareRow { key: keyof Snapshot; label: string; money: boolean }
export interface CompareGroup { title: string; rows: CompareRow[] }

/** What the preview compares, in the order a shop owner reads it. */
export const COMPARE: CompareGroup[] = [
    {
        title: 'Stock', rows: [
            { key: 'productsInStock', label: 'Products in stock', money: false },
            { key: 'batches', label: 'Batches', money: false },
            { key: 'batchesWithSupplier', label: 'Batches with a supplier', money: false },
            { key: 'stockValueLanding', label: 'Stock value (cost)', money: true },
            { key: 'stockValueMrp', label: 'Stock value (MRP)', money: true },
            { key: 'openingStock', label: 'Opening stock (1 April)', money: true },
        ],
    },
    {
        title: 'People', rows: [
            { key: 'customers', label: 'Customers', money: false },
            { key: 'creditCustomers', label: 'Credit customers', money: false },
            { key: 'suppliers', label: 'Suppliers', money: false },
            { key: 'ledgers', label: 'Ledgers', money: false },
        ],
    },
    {
        title: 'Bills this year', rows: [
            { key: 'saleBills', label: 'Sale bills', money: false },
            { key: 'salesTotal', label: 'Sales total', money: true },
            { key: 'gstCollected', label: 'GST collected', money: true },
            { key: 'saleReturns', label: 'Sale returns', money: false },
            { key: 'purchases', label: 'Purchase bills', money: false },
            { key: 'purchasesTotal', label: 'Purchases total', money: true },
            { key: 'vouchers', label: 'Receipts, payments, journals', money: false },
        ],
    },
    {
        title: 'Money', rows: [
            { key: 'customerDues', label: 'Customers owe you', money: true },
            { key: 'supplierDues', label: 'You owe suppliers', money: true },
            { key: 'cashAndBank', label: 'Cash and bank', money: true },
        ],
    },
    {
        title: 'Profit and loss', rows: [
            { key: 'plSales', label: 'Sales', money: true },
            { key: 'plPurchases', label: 'Purchases', money: true },
            { key: 'plClosingStock', label: 'Closing stock', money: true },
            { key: 'plGrossProfit', label: 'Gross profit', money: true },
            { key: 'plNetProfit', label: 'Net profit', money: true },
        ],
    },
];

const INR = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 2, minimumFractionDigits: 2 });
const COUNT = new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 });

export function formatValue(v: number | null | undefined, money: boolean): string {
    if (v === null || v === undefined || Number.isNaN(v)) return '-';
    return money ? `₹${INR.format(v)}` : COUNT.format(v);
}

/** dd-Mmm-yyyy, the way Marg and the shop write dates. */
export function formatDay(iso: string | null | undefined): string {
    if (!iso) return '-';
    const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso);
    if (Number.isNaN(d.getTime())) return '-';
    const m = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][d.getMonth()];
    return `${String(d.getDate()).padStart(2, '0')}-${m}-${d.getFullYear()}`;
}

// ── the API ─────────────────────────────────────────────────────────────────────────────────────────────────────

function authOnly(): HeadersInit {
    const token = getStoredToken();
    return token ? { Authorization: `Bearer ${token}` } : {};
}

const q = (outletId: string) => `outletId=${encodeURIComponent(outletId)}`;

/**
 * The file as it is sent: gzipped in the browser when it can (a daybook is ~50 MB, the web server takes 50 MB a
 * request; gzipped it is ~2 MB). The server reads gzip, zip and plain files alike.
 */
export async function packFile(file: File): Promise<Blob> {
    const head = new Uint8Array(await file.slice(0, 2).arrayBuffer());
    if (head[0] === 0x1f && head[1] === 0x8b) return file;                     // already gzipped
    if (typeof CompressionStream === 'undefined') return file;
    const stream = file.stream().pipeThrough(new CompressionStream('gzip'));
    return new Response(stream).blob();
}

export async function fetchImportState(outletId: string): Promise<ImportState> {
    const res = await fetch(`${API_URL}/inventory/marg-import/?${q(outletId)}`, { headers: authOnly() });
    await assertOk(res);
    return res.json();
}

export async function fetchImportRun(outletId: string, runId: string): Promise<ImportRun> {
    const res = await fetch(`${API_URL}/inventory/marg-import/${runId}/?${q(outletId)}`, { headers: authOnly() });
    await assertOk(res);
    return res.json();
}

/** Send the chosen files; the server starts the check and answers with the new run. */
export async function uploadMargFiles(outletId: string, chosen: Partial<Record<FileKind, File>>, kind: 'replace' | 'update' | 'update_master' | 'update_books' = 'replace'): Promise<ImportRun> {
    const body = new FormData();
    if (kind !== 'replace') body.append('kind', kind);
    for (const kind of ['master', 'daybook', 'stock'] as FileKind[]) {
        const file = chosen[kind];
        if (file) body.append(kind, await packFile(file), `${file.name}.gz`);
    }
    const res = await fetch(`${API_URL}/inventory/marg-import/?${q(outletId)}`, { method: 'POST', headers: authOnly(), body });
    await assertOk(res);
    return res.json();
}

/** The shop's filled-in form: its answers are used in a new check (and remembered for the next import). */
export async function uploadAnswers(outletId: string, runId: string, file: File): Promise<ImportRun> {
    const body = new FormData();
    body.append('file', file, file.name);
    const res = await fetch(`${API_URL}/inventory/marg-import/${runId}/answers/?${q(outletId)}`, { method: 'POST', headers: authOnly(), body });
    await assertOk(res);
    return res.json();
}

export interface DifferencesPage { field: string; label: string; rows: DifferenceRow[]; total: number; page: number; pages: number }

export async function fetchDifferences(outletId: string, runId: string, field: ChoiceField | 'size', q: string, page: number): Promise<DifferencesPage> {
    const p = new URLSearchParams({ outletId, field, q, page: String(page) });
    const res = await fetch(`${API_URL}/inventory/marg-import/${runId}/differences/?${p}`, { headers: authOnly() });
    await assertOk(res);
    return res.json();
}

/** Save the choices and corrections; the server checks the files again with them. `picks` = only the rows changed. */
export async function saveChoices(outletId: string, runId: string, body: {
    use: Partial<Record<ChoiceField, Use>>; fillBlanks: boolean; edits: Edit[]; picks: Record<string, Record<string, RowPick>>;
}): Promise<ImportRun> {
    const res = await fetch(`${API_URL}/inventory/marg-import/${runId}/choices/?${q(outletId)}`, {
        method: 'POST', headers: { ...authOnly(), 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    });
    await assertOk(res);
    return res.json();
}

export async function applyImport(
    outletId: string, runId: string, payload: { confirm: string; password: string; acceptOpenIssues: boolean; acceptShorterBooks?: boolean },
): Promise<ImportRun> {
    const res = await fetch(`${API_URL}/inventory/marg-import/${runId}/apply/?${q(outletId)}`, {
        method: 'POST', headers: { ...authOnly(), 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
    });
    await assertOk(res);
    return res.json();
}

export const DOWNLOAD_NAMES: Record<DownloadKind, string> = {
    shop: 'please-fill-shop.xlsx', accountant: 'please-check-accountant.xlsx', report: 'stock-check.xlsx',
};

export async function downloadImportFile(outletId: string, runId: string, kind: DownloadKind): Promise<void> {
    const res = await fetch(`${API_URL}/inventory/marg-import/${runId}/files/${kind}/?${q(outletId)}`, { headers: authOnly() });
    await assertOk(res);
    const href = URL.createObjectURL(await res.blob());
    const link = document.createElement('a');
    link.href = href;
    link.download = DOWNLOAD_NAMES[kind];
    document.body.appendChild(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(href);
}
