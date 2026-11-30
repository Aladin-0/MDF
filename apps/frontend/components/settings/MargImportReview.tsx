'use client';

import { useEffect, useState } from 'react';
import { AlertTriangle, ChevronDown, Loader2, Search, X } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { apiErrorMessage } from '@/lib/apiError';
import { cn } from '@/lib/utils';
import {
    DEFAULT_USE, EDIT_FIELDS, EDIT_LABELS, editKey, fetchDifferences, formatValue, mergeEdits,
    type ChoiceField, type DifferenceGroup, type DifferencesPage, type Edit, type IssueGroup, type RowPick, type Use,
} from '@/lib/margImport';

const USE_LABELS: Record<Use, string> = { marg: "Use Marg's", mediflow: "Keep MediFlow's", each: 'Let me choose each one' };

/**
 * Where a product MediFlow already has and Marg's files disagree (HSN, GST, pack type, company, a batch's MRP): one
 * choice per column, or row by row. Only rows of the last check are listed; a change is used after "Save and check again".
 */
export function DifferencesPanel({ outletId, runId, groups, filled, fillForced, sizeChanges = 0, use, onUse, fillBlanks, onFillBlanks, picks, onPick }: {
    outletId: string; runId: string; groups: Record<string, DifferenceGroup>; filled: Record<string, number>; fillForced?: boolean; sizeChanges?: number;
    use: Partial<Record<ChoiceField, Use>>; onUse: (f: ChoiceField, u: Use) => void;
    fillBlanks: boolean; onFillBlanks: (v: boolean) => void;
    picks: Record<string, Record<string, RowPick>>; onPick: (f: ChoiceField, key: string, p: RowPick) => void;
}) {
    const fields = Object.keys(groups) as ChoiceField[];
    const filledTotal = Object.values(filled).reduce((a, b) => a + b, 0);
    return (
        <section className="rounded-lg border p-4 space-y-4">
            <div>
                <h3 className="text-sm font-semibold text-muted-foreground uppercase tracking-wide">MediFlow and Marg differ</h3>
                <p className="text-xs text-muted-foreground mt-1">
                    For products MediFlow already has. Product names stay MediFlow&apos;s. The pack size always follows Marg, because Marg counts
                    its stock and prices in it. Products another outlet uses are never changed.
                </p>
            </div>
            {sizeChanges > 0 && <SizeChanges outletId={outletId} runId={runId} count={sizeChanges} />}
            {fields.length === 0 && sizeChanges === 0 && <p className="text-sm">No differences: every value MediFlow has agrees with Marg.</p>}
            {fields.map((f) => (
                <FieldChoice key={f} outletId={outletId} runId={runId} field={f} group={groups[f]}
                    use={use[f] ?? DEFAULT_USE[f]} onUse={(u) => onUse(f, u)} picks={picks[f] ?? {}} onPick={(k, p) => onPick(f, k, p)} />
            ))}
            <label className="flex gap-2 items-start text-sm">
                <input type="checkbox" className="mt-1" checked={fillBlanks || !!fillForced} disabled={!!fillForced}
                    onChange={(e) => onFillBlanks(e.target.checked)} />
                <span>
                    Where Marg has no HSN or GST, use MediFlow&apos;s
                    {fillForced && <span className="text-muted-foreground"> (always, when no master file is sent: Marg&apos;s HSN and GST are in it)</span>}
                    {filledTotal > 0 && <span className="text-emerald-700"> ({filledTotal} filled in the last check)</span>}
                </span>
            </label>
        </section>
    );
}

/** Pack sizes Marg changes: shown so nobody is surprised at the counter, but not a choice (Marg counts its stock in them). */
function SizeChanges({ outletId, runId, count }: { outletId: string; runId: string; count: number }) {
    const [open, setOpen] = useState(false);
    return (
        <div className="rounded-md border border-amber-300 bg-amber-50/50">
            <button type="button" className="flex items-start gap-2 text-sm text-left w-full px-3 py-2" onClick={() => setOpen((o) => !o)}>
                <ChevronDown className={cn('w-4 h-4 mt-0.5 shrink-0 transition-transform', open && 'rotate-180')} />
                <span className="flex-1 min-w-0">
                    <span className="font-medium">Pack size will change for {count} product{count === 1 ? '' : 's'}</span>
                    <span className="block text-xs text-muted-foreground">
                        Marg&apos;s size is used, because Marg&apos;s stock and prices are counted in it. If one looks wrong, correct it in Marg
                        (or in the shop form&apos;s pack size) and check again.
                    </span>
                </span>
            </button>
            {open && <DifferenceRows outletId={outletId} runId={runId} field="size" each={false} picks={{}} onPick={() => undefined} />}
        </div>
    );
}

function FieldChoice({ outletId, runId, field, group, use, onUse, picks, onPick }: {
    outletId: string; runId: string; field: ChoiceField; group: DifferenceGroup; use: Use; onUse: (u: Use) => void;
    picks: Record<string, RowPick>; onPick: (key: string, p: RowPick) => void;
}) {
    const [open, setOpen] = useState(false);
    return (
        <div className="rounded-md border">
            <div className="flex flex-col sm:flex-row sm:items-center gap-2 px-3 py-2">
                <button type="button" className="flex items-center gap-2 text-sm text-left flex-1 min-w-0" onClick={() => setOpen((o) => !o)}>
                    <ChevronDown className={cn('w-4 h-4 shrink-0 transition-transform', open && 'rotate-180')} />
                    <span className="font-medium">{group.label}</span>
                    <span className="text-muted-foreground">· {group.count} differ</span>
                </button>
                <select aria-label={`${group.label}: which to load`} value={use} onChange={(e) => { onUse(e.target.value as Use); if (e.target.value === 'each') setOpen(true); }}
                    className="h-9 w-full sm:w-56 rounded-md border border-input bg-background px-2 text-sm">
                    {(Object.keys(USE_LABELS) as Use[]).map((u) => <option key={u} value={u}>{USE_LABELS[u]}</option>)}
                </select>
            </div>
            {use === 'each' && group.unchosen > 0 && (
                <p className="px-3 pb-2 text-xs text-amber-700">{group.unchosen} not chosen yet: Marg&apos;s value is used for them.</p>
            )}
            {open && <DifferenceRows outletId={outletId} runId={runId} field={field} each={use === 'each'} picks={picks} onPick={onPick} />}
        </div>
    );
}

function DifferenceRows({ outletId, runId, field, each, picks, onPick }: {
    outletId: string; runId: string; field: ChoiceField | 'size'; each: boolean; picks: Record<string, RowPick>; onPick: (key: string, p: RowPick) => void;
}) {
    const [q, setQ] = useState('');
    const [page, setPage] = useState(1);
    const [data, setData] = useState<DifferencesPage | null>(null);
    const [error, setError] = useState('');

    useEffect(() => {
        let stop = false;
        const t = setTimeout(() => {
            fetchDifferences(outletId, runId, field, q, page)
                .then((d) => { if (!stop) { setData(d); setError(''); } })
                .catch((e) => { if (!stop) setError(apiErrorMessage(e)); });
        }, q ? 300 : 0);
        return () => { stop = true; clearTimeout(t); };
    }, [outletId, runId, field, q, page]);

    return (
        <div className="border-t px-3 py-2 space-y-2">
            <div className="relative">
                <Search className="w-4 h-4 absolute left-2 top-2.5 text-muted-foreground" />
                <Input value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} placeholder="Find a product" className="pl-8 h-9 text-sm" />
            </div>
            {error && <p className="text-sm text-red-700">{error}</p>}
            {!data && !error && <p className="text-xs text-muted-foreground flex gap-2"><Loader2 className="w-4 h-4 animate-spin" /> Loading…</p>}
            {data && (
                <ul className="divide-y text-sm">
                    {data.rows.map((r) => {
                        const local = picks[r.key];
                        const current = local ? local.use : (r.picked ?? null);
                        const used = current ?? r.use;
                        const pick = (u: 'mediflow' | 'marg') => onPick(r.key, { use: u, mediflow: r.mediflow, marg: r.marg });
                        return (
                            <li key={r.key} className="py-2 space-y-1">
                                <p className="font-medium text-xs sm:text-sm">{r.product}{r.batch && <span className="text-muted-foreground"> · {r.batch}</span>}</p>
                                <div className="grid grid-cols-2 gap-2">
                                    {(['mediflow', 'marg'] as const).map((side) => (
                                        <button key={side} type="button" disabled={!each} onClick={() => pick(side)}
                                            className={cn('rounded-md border px-2 py-1.5 text-left text-xs min-w-0',
                                                used === side ? 'border-primary bg-primary/10' : 'border-input',
                                                each ? 'hover:bg-muted' : 'cursor-default')}>
                                            <span className="block text-[10px] uppercase tracking-wide text-muted-foreground">
                                                {field === 'size' ? (side === 'mediflow' ? 'MediFlow now' : 'After import') : side === 'mediflow' ? 'MediFlow' : 'Marg'}
                                            </span>
                                            <span className="block break-words">{(side === 'mediflow' ? r.mediflow : r.marg) || '-'}</span>
                                        </button>
                                    ))}
                                </div>
                            </li>
                        );
                    })}
                    {data.total === 0 && <li className="py-2 text-muted-foreground">Nothing found.</li>}
                </ul>
            )}
            {data && data.pages > 1 && (
                <div className="flex items-center justify-between text-xs">
                    <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</Button>
                    <span>Page {data.page} of {data.pages}</span>
                    <Button variant="outline" size="sm" disabled={page >= data.pages} onClick={() => setPage((p) => p + 1)}>Next</Button>
                </div>
            )}
        </div>
    );
}

/** One problem list, each row correctable on the screen (the same answers the shop's Excel form gives). */
export function IssueList({ kind, group, edits, onEdits }: { kind: string; group: IssueGroup; edits: Edit[]; onEdits: (e: Edit[]) => void }) {
    const fields = EDIT_FIELDS[kind] ?? [];
    return (
        <details className="rounded-md border">
            <summary className="flex items-center gap-2 cursor-pointer px-3 py-2 text-sm list-none">
                {group.blocksBilling ? <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" /> : <ChevronDown className="w-4 h-4 text-muted-foreground shrink-0" />}
                <span className="flex-1 min-w-0">{group.label}{group.blocksBilling && <span className="text-amber-700"> (cannot be billed until fixed)</span>}</span>
                <span className="font-semibold tabular-nums">{group.count}</span>
            </summary>
            <ul className="max-h-96 overflow-y-auto border-t divide-y text-xs">
                {group.rows.map((r, i) => {
                    const base = { kind, product: r.product, batch: r.batch };
                    const mine = edits.find((e) => editKey(e) === editKey(base));
                    const set = (k: keyof Edit, v: string) => {
                        const next: Edit = { ...base, ...(mine ?? {}) };
                        if (v === '') delete next[k];
                        else if (k === 'hsn') next.hsn = v.trim();
                        else if (Number.isNaN(Number(v))) return;              // "." while typing: wait for the digits
                        else (next as unknown as Record<string, unknown>)[k] = Number(v);
                        onEdits(mergeEdits(edits, next));
                    };
                    return (
                        <li key={i} className="px-3 py-2 space-y-1.5">
                            <div>
                                <span className="font-medium">{r.product}</span>{r.batch && <span className="text-muted-foreground"> · {r.batch}</span>}
                                <span className="block text-muted-foreground">{r.detail}</span>
                            </div>
                            {fields.length > 0 && (
                                <div className="flex flex-wrap gap-2 items-end">
                                    {fields.map((k) => (
                                        <label key={k} className="space-y-0.5 w-[calc(50%-0.25rem)] sm:w-32">
                                            <span className="block text-[10px] text-muted-foreground">{EDIT_LABELS[k]}</span>
                                            <Input inputMode={k === 'hsn' ? 'numeric' : 'decimal'} className="h-8 text-xs"
                                                value={mine?.[k] !== undefined ? String(mine[k]) : ''}
                                                onChange={(e) => set(k, e.target.value.replace(/[^0-9.]/g, ''))} />
                                        </label>
                                    ))}
                                    {r.suggest !== undefined && mine?.mrp === undefined && (
                                        <Button type="button" variant="outline" size="sm" className="h-8 text-xs" onClick={() => set('mrp', String(r.suggest))}>
                                            Use MediFlow&apos;s MRP {formatValue(r.suggest, true)}
                                        </Button>
                                    )}
                                </div>
                            )}
                        </li>
                    );
                })}
                {group.count > group.rows.length && <li className="px-3 py-1.5 text-muted-foreground">…and {group.count - group.rows.length} more (use the shop form for these).</li>}
            </ul>
        </details>
    );
}

/** Corrections saved earlier: once a row is fixed it leaves the problem lists, so this is where it can be undone. */
export function CorrectionsList({ edits, onEdits }: { edits: Edit[]; onEdits: (e: Edit[]) => void }) {
    if (!edits.length) return null;
    return (
        <details className="rounded-md border">
            <summary className="cursor-pointer px-3 py-2 text-sm list-none flex justify-between">
                <span>Your corrections</span><span className="font-semibold tabular-nums">{edits.length}</span>
            </summary>
            <ul className="max-h-64 overflow-y-auto border-t divide-y text-xs">
                {edits.map((e) => (
                    <li key={editKey(e)} className="px-3 py-1.5 flex items-center gap-2">
                        <span className="flex-1 min-w-0">
                            <span className="font-medium">{e.product}</span>{e.batch && <span className="text-muted-foreground"> · {e.batch}</span>}
                            <span className="block text-muted-foreground">
                                {(Object.keys(EDIT_LABELS) as (keyof Edit)[]).filter((k) => e[k] !== undefined).map((k) => `${EDIT_LABELS[k]} ${e[k]}`).join(' · ')}
                            </span>
                        </span>
                        <button type="button" aria-label="Remove this correction" className="p-1 rounded hover:bg-muted"
                            onClick={() => onEdits(edits.filter((x) => editKey(x) !== editKey(e)))}>
                            <X className="w-4 h-4" />
                        </button>
                    </li>
                ))}
            </ul>
        </details>
    );
}
