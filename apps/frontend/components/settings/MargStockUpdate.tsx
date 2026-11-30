'use client';

import { useEffect, useState } from 'react';
import Link from 'next/link';
import { ArrowRight, CheckCircle2, Loader2, Search, Upload, XCircle } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { ModalShell, ModalSection } from '@/components/shared/ModalShell';
import { apiErrorMessage } from '@/lib/apiError';
import { cn } from '@/lib/utils';
import { applyImport, formatDay, formatValue, isRunning, uploadMargFiles, type ImportRun, type ImportState } from '@/lib/margImport';
import {
    BULK_LABELS, TABS, fetchStockRows, optionsOf, packOf, saveStockChoices, typedUnits, unitsText,
    type Bulk, type RowChoice, type RowsPage, type StockRow, type StockSummary, type StockTotals, type Tab,
} from '@/lib/margStockUpdate';

/**
 * "Update stock": Marg's stock report into an outlet that already works in MediFlow. Nothing is deleted; MediFlow's
 * numbers stay unless the user picks otherwise; every choice is saved at once and the totals follow.
 */
export function MargStockUpdate({ outletId, outletName, state, run, onRun, onDone }: {
    outletId: string; outletName: string; state: ImportState; run: ImportRun | null;
    onRun: (r: ImportRun) => void; onDone: () => void;
}) {
    const [stock, setStock] = useState<File | undefined>();
    const [master, setMaster] = useState<File | undefined>();
    const [sending, setSending] = useState(false);
    const [error, setError] = useState('');
    const showPicker = !run || !isRunning(run.status);

    async function compare() {
        if (!stock) return;
        setSending(true);
        setError('');
        try {
            onRun(await uploadMargFiles(outletId, { stock, ...(master ? { master } : {}) }, 'update'));
            setStock(undefined);
            setMaster(undefined);
        } catch (e) {
            setError(apiErrorMessage(e, 'The file could not be sent.'));
        } finally {
            setSending(false);
        }
    }

    return (
        <div className="space-y-5">
            {error && <ErrorBox text={error} />}
            {run && isRunning(run.status) && (
                <div className="rounded-lg border p-4 flex items-start gap-3">
                    <Loader2 className="w-5 h-5 animate-spin text-primary shrink-0" />
                    <div>
                        <p className="font-medium">{run.status === 'importing' ? 'Updating the stock…' : 'Comparing Marg with MediFlow…'}</p>
                        <p className="text-sm text-muted-foreground">{run.progress || 'Waiting to start'}. This takes a few seconds.</p>
                    </div>
                </div>
            )}
            {run?.status === 'failed' && <ErrorBox text={`It did not work. Nothing was changed. ${run.error}`} />}
            {run?.status === 'done' && run.preview?.result && <Done run={run} />}
            {run?.status === 'checked' && run.preview?.stock && (
                <Review outletId={outletId} outletName={outletName} run={run} onRun={onRun} onDone={onDone} />
            )}

            {showPicker && (
                <section className="rounded-lg border p-4 space-y-4">
                    <h3 className="text-base font-semibold">{run ? 'Compare another stock report' : 'Step 1: choose Marg\'s stock report'}</h3>
                    <div className="grid gap-4 sm:grid-cols-2">
                        <div className="space-y-1 min-w-0">
                            <Label htmlFor="upd-stock">Stock report (.xls)</Label>
                            <Input id="upd-stock" type="file" accept=".xls,.gz" className="text-xs" onChange={(e) => setStock(e.target.files?.[0])} />
                            <p className="text-[11px] text-muted-foreground">Marg: Stock report, batch-wise</p>
                        </div>
                        <div className="space-y-1 min-w-0">
                            <Label htmlFor="upd-master">Master file (.xml) <span className="font-normal text-muted-foreground">optional</span></Label>
                            <Input id="upd-master" type="file" accept=".xml,.zip,.gz" className="text-xs" onChange={(e) => setMaster(e.target.files?.[0])} />
                            <p className="text-[11px] text-muted-foreground">
                                {state.kept?.master ? `Not needed: the last one (${formatDay(state.kept.master.date)}) is used.` : 'Gives Marg\'s pack sizes for products MediFlow does not have yet.'}
                            </p>
                        </div>
                    </div>
                    <Button className="w-full sm:w-auto" disabled={!stock || sending || state.busy} onClick={compare}>
                        {sending ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Upload className="w-4 h-4 mr-2" />} Compare with MediFlow
                    </Button>
                    <p className="text-xs text-muted-foreground">Comparing changes nothing. You see every difference first.</p>
                </section>
            )}
        </div>
    );
}

function ErrorBox({ text }: { text: string }) {
    return (
        <div className="flex gap-3 rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-800" role="alert">
            <XCircle className="w-4 h-4 mt-0.5 shrink-0" /><p>{text}</p>
        </div>
    );
}

const TOTAL_ROWS: { key: keyof StockTotals; label: string; money: boolean; decimals?: boolean }[] = [
    { key: 'products', label: 'Products in stock', money: false },
    { key: 'batches', label: 'Batches in stock', money: false },
    { key: 'packs', label: 'Total stock (packs)', money: false },
    { key: 'cost', label: 'Stock value (cost)', money: true },
    { key: 'mrp', label: 'Stock value (MRP)', money: true },
];

function Totals({ now, after, done }: { now: StockTotals; after: StockTotals; done?: boolean }) {
    return (
        <div className="rounded-lg border overflow-hidden">
            <table className="w-full text-xs sm:text-sm">
                <thead className="bg-muted/50 text-xs text-muted-foreground">
                    <tr>
                        <th className="text-left font-medium px-2 sm:px-3 py-2"></th>
                        <th className="text-right font-medium px-2 sm:px-3 py-2">{done ? 'Before' : 'Now'}</th>
                        <th className="text-right font-medium px-2 sm:px-3 py-2">{done ? 'After' : 'After update'}</th>
                    </tr>
                </thead>
                <tbody>
                    {TOTAL_ROWS.map((r) => {
                        const a = now[r.key], b = after[r.key];
                        const changed = Math.abs(a - b) > 0.004;
                        return (
                            <tr key={r.key} className="border-t">
                                <td className="px-2 sm:px-3 py-1.5">{r.label}</td>
                                <td className="px-2 sm:px-3 py-1.5 text-right tabular-nums text-muted-foreground whitespace-nowrap">{formatValue(a, r.money)}</td>
                                <td className={cn('px-2 sm:px-3 py-1.5 text-right tabular-nums whitespace-nowrap', changed && 'font-semibold text-primary')}>{formatValue(b, r.money)}</td>
                            </tr>
                        );
                    })}
                </tbody>
            </table>
        </div>
    );
}

function Review({ outletId, outletName, run, onRun, onDone }: {
    outletId: string; outletName: string; run: ImportRun; onRun: (r: ImportRun) => void; onDone: () => void;
}) {
    const [summary, setSummary] = useState<StockSummary>(run.preview!.stock!);
    const [bulk, setBulk] = useState<Bulk>((run.choices?.bulk as Bulk) || 'keep');
    const firstTab: Tab = summary.needChoice > 0 ? 'needs' : summary.counts.different > 0 ? 'different' : summary.counts.new > 0 ? 'new' : 'only_mediflow';
    const [tab, setTab] = useState<Tab>(firstTab);
    const [search, setSearch] = useState('');
    const [page, setPage] = useState(1);
    const [data, setData] = useState<RowsPage | null>(null);
    const [saving, setSaving] = useState(false);
    const [error, setError] = useState('');
    const [confirm, setConfirm] = useState(false);
    const [reload, setReload] = useState(0);
    const preview = run.preview!;

    useEffect(() => {
        let stop = false;
        const t = setTimeout(() => {
            fetchStockRows(outletId, run.id, tab, search, page)
                .then((d) => { if (!stop) { setData(d); setError(''); } })
                .catch((e) => { if (!stop) setError(apiErrorMessage(e)); });
        }, search ? 300 : 0);
        return () => { stop = true; clearTimeout(t); };
    }, [outletId, run.id, tab, search, page, reload]);

    async function save(body: Parameters<typeof saveStockChoices>[2]) {
        setSaving(true);
        setError('');
        try {
            const r = await saveStockChoices(outletId, run.id, body);
            setSummary(r.stock);
            setBulk(r.bulk);
            setReload((n) => n + 1);
        } catch (e) {
            setError(apiErrorMessage(e, 'Your choice could not be saved.'));
        } finally {
            setSaving(false);
        }
    }

    const ready = summary.needChoice === 0 && summary.changes > 0;
    return (
        <div className="space-y-5">
            <p className="text-sm text-slate-600">
                Marg stock report of <b>{formatDay(preview.stockDate)}</b> · {preview.company}. Nothing in MediFlow is deleted; only what you choose below changes.
            </p>
            {(preview.notes ?? []).length > 0 && (
                <ul className="list-disc pl-5 text-sm text-amber-900 bg-amber-50 border border-amber-200 rounded-lg py-2 pr-3">
                    {preview.notes!.slice(0, 5).map((n, i) => <li key={i}>{n}</li>)}
                </ul>
            )}

            <section className="space-y-2">
                <h3 className="text-base font-semibold">What your stock will be</h3>
                <Totals now={summary.now} after={summary.after} />
            </section>

            <section className="rounded-lg border p-4 space-y-3">
                <h3 className="text-base font-semibold">Where MediFlow and Marg have different stock</h3>
                <div className="grid gap-2 sm:grid-cols-3">
                    {(Object.keys(BULK_LABELS) as Bulk[]).map((b) => (
                        <button key={b} type="button" disabled={saving} onClick={() => save({ bulk: b, clearRows: true })}
                            className={cn('rounded-lg border px-3 py-2.5 text-sm text-left', bulk === b ? 'border-primary bg-primary/10 font-medium' : 'hover:bg-muted')}>
                            {BULK_LABELS[b]}{b === 'keep' && <span className="block text-xs text-muted-foreground font-normal">The safe choice (default)</span>}
                        </button>
                    ))}
                </div>
                <p className="text-xs text-muted-foreground">This sets all of them at once. You can still change any single batch in the list.</p>
            </section>

            <section className="space-y-3">
                <div className="flex gap-1.5 overflow-x-auto no-scrollbar pb-1">
                    {TABS.map((t) => {
                        const n = t.id === 'changes' ? summary.changes : t.id === 'needs' ? summary.needChoice : summary.counts[t.id];
                        if (t.id !== 'changes' && t.id !== 'different' && n === 0) return null;
                        const attention = t.id === 'needs';
                        return (
                            <button key={t.id} type="button" onClick={() => { setTab(t.id); setPage(1); }}
                                className={cn('shrink-0 rounded-full border px-3 py-1.5 text-sm whitespace-nowrap',
                                    tab === t.id ? 'bg-primary text-primary-foreground border-primary' : attention ? 'border-amber-400 bg-amber-50 text-amber-900' : 'hover:bg-muted')}>
                                {t.label} <span className="tabular-nums">({n})</span>
                            </button>
                        );
                    })}
                </div>
                <p className="text-sm text-muted-foreground">{TABS.find((t) => t.id === tab)?.hint}</p>
                {tab === 'needs' && summary.needChoice > 0 && (
                    <div className="rounded-lg border border-amber-200 bg-amber-50/60 p-3 space-y-2">
                        <p className="text-sm font-medium text-amber-950">
                            Decide all {summary.needChoice} remaining at once
                        </p>
                        <div className="flex flex-wrap gap-2">
                            <Button type="button" variant="outline" size="sm" disabled={saving} onClick={() => save({ bulkNeeds: 'keep' })}>
                                Keep MediFlow&apos;s &amp; skip unclear
                            </Button>
                            <Button type="button" variant="outline" size="sm" disabled={saving} onClick={() => save({ bulkNeeds: 'same_marg' })}>
                                Same batch, use Marg&apos;s
                            </Button>
                            <Button type="button" variant="outline" size="sm" disabled={saving} onClick={() => save({ bulkNeeds: 'add' })}>
                                Different batch, add all
                            </Button>
                        </div>
                        <p className="text-xs text-muted-foreground">
                            Sets all undecided rows in this tab. Rows you already chose stay as you set them.
                        </p>
                    </div>
                )}
                <div className="relative">
                    <Search className="w-4 h-4 absolute left-2.5 top-2.5 text-muted-foreground" />
                    <Input value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} placeholder="Find a product or batch" className="pl-8 h-9" />
                </div>
                {error && <ErrorBox text={error} />}
                {!data && <p className="text-sm text-muted-foreground flex gap-2"><Loader2 className="w-4 h-4 animate-spin" /> Loading…</p>}
                {data && (
                    <ul className="space-y-2">
                        {data.rows.map((r) => <RowCard key={r.key} row={r} saving={saving} onChoose={(c) => save({ rows: { [r.key]: c } })} />)}
                        {data.total === 0 && <li className="text-sm text-muted-foreground rounded-lg border p-3">Nothing here.</li>}
                    </ul>
                )}
                {data && data.pages > 1 && (
                    <div className="flex items-center justify-between text-sm">
                        <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => setPage((p) => p - 1)}>Previous</Button>
                        <span>Page {data.page} of {data.pages}</span>
                        <Button variant="outline" size="sm" disabled={page >= data.pages} onClick={() => setPage((p) => p + 1)}>Next</Button>
                    </div>
                )}
            </section>

            <div className="sticky bottom-2 z-10 rounded-lg border bg-background p-3 shadow-md flex flex-col sm:flex-row sm:items-center gap-2">
                <p className="flex-1 text-sm">
                    {summary.needChoice > 0
                        ? <span className="text-amber-800"><b>{summary.needChoice}</b> batch(es) in &quot;Needs your choice&quot; must be decided first.</span>
                        : summary.changes > 0
                            ? <><b>{summary.changes}</b> batch(es) will change · stock value after: <b>{formatValue(summary.after.cost, true)}</b></>
                            : <span className="text-muted-foreground">Nothing will change yet: every batch keeps MediFlow&apos;s stock.</span>}
                </p>
                {summary.needChoice > 0 && (
                    <Button type="button" variant="outline" size="sm" className="w-full sm:w-auto" disabled={saving}
                        onClick={() => save({ bulkNeeds: 'keep' })}>
                        Keep MediFlow&apos;s for these {summary.needChoice}
                    </Button>
                )}
                <Button className="w-full sm:w-auto" disabled={!ready || saving} onClick={() => setConfirm(true)}>
                    Update stock <ArrowRight className="w-4 h-4 ml-2" />
                </Button>
            </div>

            <ConfirmUpdate open={confirm} onClose={() => setConfirm(false)} outletName={outletName} summary={summary}
                onConfirm={async (payload) => {
                    const r = await applyImport(outletId, run.id, payload);
                    setConfirm(false);
                    onRun(r);
                    if (r.status === 'done') onDone();
                }} />
        </div>
    );
}

const KIND_WORDS: Record<string, string> = {
    different: 'Different stock', new: 'Only in Marg', lookalike: 'Looks the same', only_mediflow: 'Only in MediFlow', same: 'Same',
};

function RowCard({ row, saving, onChoose }: { row: StockRow; saving: boolean; onChoose: (c: RowChoice | null) => void }) {
    const options = optionsOf(row);
    const current = row.choice?.use ?? null;
    const pack = packOf(row);
    const [typing, setTyping] = useState(false);
    const [packs, setPacks] = useState('');
    const [loose, setLoose] = useState('');
    const [mrp, setMrp] = useState(row.picked?.mrp ? String(row.picked.mrp) : '');
    const typed = typedUnits(packs, loose, pack);
    const ownShown = typing || current === 'own';
    const choose = (use: RowChoice['use']) => {
        if (use === 'own') { setTyping(true); return; }
        setTyping(false);
        onChoose({ use, ...(mrp && (row.kind === 'new' || row.kind === 'lookalike') ? { mrp: Number(mrp) } : {}) });
    };
    return (
        <li className={cn('rounded-lg border p-3 space-y-2.5', !current && 'border-amber-400 bg-amber-50/40')}>
            <div className="flex flex-wrap items-baseline gap-x-2">
                <span className="font-semibold">{row.product}</span>
                {row.newProduct && <span className="text-[11px] rounded bg-sky-100 text-sky-800 px-1.5">new product</span>}
                <span className="text-xs text-muted-foreground">{KIND_WORDS[row.kind]}</span>
            </div>
            <div className="grid grid-cols-2 gap-2 text-sm">
                <div className="rounded-md bg-muted/50 px-2.5 py-1.5 min-w-0">
                    <span className="block text-[11px] uppercase tracking-wide text-muted-foreground">MediFlow</span>
                    {row.mediflowUnits !== undefined && row.mediflowUnits !== null
                        ? <><b>{unitsText(row.mediflowUnits, row.mediflowPack)}</b><span className="block text-xs text-muted-foreground truncate">Batch {row.mediflowBatch}{row.expiry ? ` · exp ${formatDay(row.expiry)}` : ''}</span></>
                        : <span className="text-muted-foreground">Not here</span>}
                </div>
                <div className="rounded-md bg-muted/50 px-2.5 py-1.5 min-w-0">
                    <span className="block text-[11px] uppercase tracking-wide text-muted-foreground">Marg</span>
                    {row.margUnits !== null
                        ? <><b>{unitsText(row.margUnits, row.kind === 'new' ? row.margPack : row.mediflowPack ?? row.margPack)}</b><span className="block text-xs text-muted-foreground truncate">Batch {row.batch}{row.note ? ` · ${row.note}` : ''}</span></>
                        : <span className="text-muted-foreground">Not in Marg</span>}
                </div>
            </div>
            {options.length > 0 && (
                <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={`What to do with ${row.product}`}>
                    {options.map((o) => {
                        const on = o.use === 'own' ? ownShown : current === o.use && !typing;
                        return (
                            <button key={o.use} type="button" role="radio" aria-checked={on} disabled={saving} onClick={() => choose(o.use)}
                                className={cn('rounded-full border px-3 py-1.5 text-xs sm:text-sm', on ? 'border-primary bg-primary text-primary-foreground' : 'hover:bg-muted')}>
                                {o.label}
                            </button>
                        );
                    })}
                </div>
            )}
            {ownShown && (
                <div className="flex flex-wrap items-end gap-2">
                    <label className="space-y-0.5 w-24">
                        <span className="block text-[11px] text-muted-foreground">{pack.type || 'packs'}</span>
                        <Input inputMode="numeric" className="h-9" value={packs} onChange={(e) => setPacks(e.target.value.replace(/[^0-9]/g, ''))} />
                    </label>
                    {pack.loose && (
                        <label className="space-y-0.5 w-24">
                            <span className="block text-[11px] text-muted-foreground">+ loose {pack.unit || 'units'}</span>
                            <Input inputMode="numeric" className="h-9" value={loose} onChange={(e) => setLoose(e.target.value.replace(/[^0-9]/g, ''))} />
                        </label>
                    )}
                    <Button size="sm" className="h-9" disabled={saving || typed.units === undefined || (packs === '' && loose === '')}
                        onClick={() => { onChoose({ use: 'own', units: typed.units!, ...(mrp ? { mrp: Number(mrp) } : {}) }); setTyping(false); }}>
                        Use {typed.units !== undefined ? unitsText(typed.units, pack) : ''}
                    </Button>
                    {typed.error && <span className="text-xs text-red-700">{typed.error}</span>}
                </div>
            )}
            {(row.kind === 'new' || row.kind === 'lookalike') && row.mrpMissing && current !== 'skip' && current !== 'same_keep' && current !== 'same_marg' && (
                <div className="flex flex-wrap items-end gap-2">
                    <label className="space-y-0.5 w-32">
                        <span className="block text-[11px] text-amber-800">Marg has no MRP: type it</span>
                        <Input inputMode="decimal" className="h-9" value={mrp} onChange={(e) => setMrp(e.target.value.replace(/[^0-9.]/g, ''))} />
                    </label>
                    <Button size="sm" variant="outline" className="h-9" disabled={saving || !(Number(mrp) > 0)}
                        onClick={() => onChoose({ use: current === 'own' ? 'own' : 'add', ...(current === 'own' && row.choice?.units !== undefined ? { units: row.choice.units } : {}), mrp: Number(mrp) })}>
                        Save MRP
                    </Button>
                    {row.choice?.mrp && <span className="text-xs text-emerald-700">MRP {formatValue(row.choice.mrp, true)} saved</span>}
                </div>
            )}
            {current === 'own' && row.choice?.units !== undefined && !typing && (
                <p className="text-xs text-emerald-700">Your count: {unitsText(row.choice.units, pack)}</p>
            )}
        </li>
    );
}

function ConfirmUpdate({ open, onClose, outletName, summary, onConfirm }: {
    open: boolean; onClose: () => void; outletName: string; summary: StockSummary;
    onConfirm: (p: { confirm: string; password: string; acceptOpenIssues: boolean }) => Promise<void>;
}) {
    const [name, setName] = useState('');
    const [password, setPassword] = useState('');
    const [accept, setAccept] = useState(false);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    useEffect(() => { if (open) { setName(''); setPassword(''); setAccept(false); setError(''); } }, [open]);
    const ready = name === outletName && password.length > 0 && (summary.addedWithoutMrp === 0 || accept) && !busy;

    async function submit() {
        setBusy(true);
        setError('');
        try {
            await onConfirm({ confirm: name, password, acceptOpenIssues: accept });
        } catch (e) {
            setError(apiErrorMessage(e, 'The update could not start.'));
        } finally {
            setBusy(false);
        }
    }

    return (
        <ModalShell open={open} onClose={onClose} title="Update the stock" size="sm"
            footer={<>
                <Button className="flex-1" disabled={!ready} onClick={submit}>{busy && <Loader2 className="w-4 h-4 mr-2 animate-spin" />} Update stock</Button>
                <Button variant="outline" onClick={onClose}>Cancel</Button>
            </>}>
            <ModalSection title="What happens">
                <p className="text-sm text-slate-600">
                    <b>{summary.changes}</b> batch(es) of {outletName} change as you chose. Nothing else changes and nothing is deleted.
                    Each change is written in the stock ledger as &quot;Update from Marg&quot;.
                </p>
                <div className="mt-3"><Totals now={summary.now} after={summary.after} /></div>
            </ModalSection>
            {summary.addedWithoutMrp > 0 && (
                <ModalSection title="No MRP">
                    <label className="flex gap-2 text-sm items-start">
                        <input type="checkbox" className="mt-1" checked={accept} onChange={(e) => setAccept(e.target.checked)} />
                        <span>{summary.addedWithoutMrp} new batch(es) have no MRP and cannot be billed until it is filled in. Add them anyway.</span>
                    </label>
                </ModalSection>
            )}
            <ModalSection title="Confirm">
                <div className="space-y-3">
                    <div className="space-y-1">
                        <Label htmlFor="upd-confirm-name">Type the outlet name: <b>{outletName}</b></Label>
                        <Input id="upd-confirm-name" value={name} autoComplete="off" onChange={(e) => setName(e.target.value)} />
                    </div>
                    <div className="space-y-1">
                        <Label htmlFor="upd-confirm-password">Your password</Label>
                        <Input id="upd-confirm-password" type="password" value={password} autoComplete="current-password"
                            onChange={(e) => setPassword(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && ready) submit(); }} />
                    </div>
                    {error && <p className="text-sm text-red-700" role="alert">{error}</p>}
                </div>
            </ModalSection>
        </ModalShell>
    );
}

function Done({ run }: { run: ImportRun }) {
    const r = run.preview!.result!;
    const s = run.preview!.stock;
    return (
        <div className="space-y-3">
            <div className="rounded-lg border border-emerald-300 bg-emerald-50 p-4 flex gap-3 text-emerald-900">
                <CheckCircle2 className="w-5 h-5 shrink-0" />
                <div className="text-sm space-y-1">
                    <p><b>Stock updated</b> on {formatDay(run.appliedAt)} by {run.appliedBy || 'you'}.</p>
                    <p>{r.changed} batch(es) changed, {r.added} new batch(es) added{r.productsCreated ? `, ${r.productsCreated} new product(s)` : ''}. Nothing was deleted.</p>
                    <Link href="/dashboard/stockledger" className="underline">See the changes in the Stock Ledger (&quot;Update from Marg&quot;)</Link>
                </div>
            </div>
            {s && <Totals now={s.now} after={r.stockNow} done />}
        </div>
    );
}
