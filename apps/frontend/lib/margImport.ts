/**
 * Settings -> Import from Marg: the API and the pure helpers the screen uses.
 *
 * Server: apps/inventory/marg_import_views.py (super admin only, permission `import_marg_data`).
 * The flow: upload the three Marg files -> the server CHECKS them (loads everything, measures it, rolls it back) ->
 * the user reviews the preview (Marg vs MediFlow now) and the problem lists -> types the outlet's name + password ->
 * IMPORT (the same load, kept). Both steps run in the background; the screen polls the run.
 */
import { API_URL, assertOk, getStoredToken } from '@/lib/apiClient';

export type RunStatus = 'queued' | 'checking' | 'checked' | 'importing' | 'done' | 'failed';

export interface Snapshot {
    productsInStock: number; batches: number; stockPacks: number;
    stockValueLanding: number; stockValuePurchase: number; stockValueMrp: number; openingStock: number;
    customers: number; creditCustomers: number; suppliers: number; ledgers: number;
    saleBills: number; salesTotal: number; gstCollected: number; saleReturns: number; saleReturnsTotal: number;
    purchases: number; purchasesTotal: number; vouchers: number;
    customerDues: number; supplierDues: number; cashAndBank: number;
    plSales?: number; plPurchases?: number; plClosingStock?: number; plGrossProfit?: number; plNetProfit?: number;
}

export interface IssueRow { product: string; batch: string; detail: string }
export interface IssueGroup { label: string; count: number; blocksBilling: boolean; rows: IssueRow[] }
export interface FixGroup { label: string; count: number; amount: number }

export interface Problems {
    issues: Record<string, IssueGroup>;
    fixes: Record<string, FixGroup>;
    questions: number;
    notes: string[];
    batchesWithoutSupplier: number;
}

export interface Preview {
    company: string; stockDate: string; period: { from: string; to: string };
    now: Snapshot; marg: Snapshot; locked: string; problems: Problems;
}

export interface ImportRun {
    id: string; status: RunStatus; statusLabel: string; error: string;
    company: string; stockDate: string | null; createdAt: string; createdBy: string;
    checkedAt: string | null; appliedAt: string | null; appliedBy: string;
    progress?: string; preview?: Preview | null; hasAnswers?: boolean;
    files?: { shop: boolean; accountant: boolean; report: boolean };
}

export interface ImportState {
    outlet: { id: string; name: string };
    locked: string; linkedCompany: string; busy: boolean;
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

/** Send the three files; the server starts the check and answers with the new run. */
export async function uploadMargFiles(outletId: string, chosen: Record<FileKind, File>): Promise<ImportRun> {
    const body = new FormData();
    for (const kind of ['master', 'daybook', 'stock'] as FileKind[]) {
        body.append(kind, await packFile(chosen[kind]), `${chosen[kind].name}.gz`);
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

export async function applyImport(
    outletId: string, runId: string, payload: { confirm: string; password: string; acceptOpenIssues: boolean },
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
