'use client';

import { useEffect, useState } from 'react';
import { AlertTriangle, ArrowRight, CheckCircle2, Loader2, Search, Upload, XCircle } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { ModalShell, ModalSection } from '@/components/shared/ModalShell';
import { apiErrorMessage } from '@/lib/apiError';
import { cn } from '@/lib/utils';
import { applyImport, formatDay, formatValue, isRunning, uploadMargFiles, type ImportRun, type ImportState } from '@/lib/margImport';
import {
    BILL_TABS, BILL_TYPES, BILL_WORDS, fetchBillRows, gstWarning, saveBillChoices,
    type BillRow, type BillSide, type BillTab, type BillType, type BillUse, type BillsSummary,
} from '@/lib/margBooksUpdate';

/**
 * "Update bills": Marg's daybook into an outlet that already works in MediFlow. Bills MediFlow has are left alone; a bill
 * that looks like one MediFlow has is skipped unless the user says add; new ones are added. Nothing is deleted.
 */
export function MargBooksUpdate({ outletId, outletName, state, run, onRun, onDone }: {
    outletId: string; outletName: string; state: ImportState; run: ImportRun | null;
    onRun: (r: ImportRun) => void; onDone: () => void;
}) {
    const [daybook, setDaybook] = useState<File | undefined>();
    const [sending, setSending] = useState(false);
    const [error, setError] = useState('');

    async function compare() {
        if (!daybook) return;
        setSending(true);
        setError('');
        try {
            onRun(await uploadMargFiles(outletId, { daybook }, 'update_books'));
            setDaybook(undefined);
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
                        <p className="font-medium">{run.status === 'importing' ? 'Adding the bills…' : 'Comparing Marg\'s bills with MediFlow\'s…'}</p>
                        <p className="text-sm text-muted-foreground">{run.progress || 'Waiting to start'}. This takes a few seconds.</p>
                    </div>
                </div>
            )}
            {run?.status === 'failed' && <ErrorBox text={`It did not work. Nothing was changed. ${run.error}`} />}
            {run?.status === 'done' && <Done run={run} />}
            {run?.status === 'checked' && run.preview?.books && (
                <Review outletId={outletId} outletName={outletName} run={run} onRun={onRun} onDone={onDone} />
            )}
            {(!run || !isRunning(run.status)) && (
                <section className="rounded-lg border p-4 space-y-4">
                    <h3 className="text-base font-semibold">{run ? 'Compare another daybook' : 'Step 1: choose Marg\'s daybook'}</h3>
                    <p className="text-xs text-muted-foreground">
                        Add new customers and products first (&quot;Update customers &amp; products&quot;), so every bill finds its customer and medicines.
                    </p>
                    <div className="space-y-1 max-w-md">
                        <Label htmlFor="upd-daybook">Daybook file (.xml)</Label>
                        <Input id="upd-daybook" type="file" accept=".xml,.zip,.gz" className="text-xs" onChange={(e) => setDaybook(e.target.files?.[0])} />
                        <p className="text-[11px] text-muted-foreground">Marg: Daybook export (bills, purchases, returns, receipts, payments)</p>
                    </div>
                    <Button className="w-full sm:w-auto" disabled={!daybook || sending || state.busy} onClick={compare}>
                        {sending ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Upload className="w-4 h-4 mr-2" />} Compare with MediFlow
                    </Button>
                    <p className="text-xs text-muted-foreground">Comparing changes nothing. You see every bill first.</p>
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

function Review({ outletId, outletName, run, onRun, onDone }: {
    outletId: string; outletName: string; run: ImportRun; onRun: (r: ImportRun) => void; onDone: () => void;
}) {
    const [summary, setSummary] = useState<BillsSummary>(run.preview!.books!);
    const saved = run.choices as unknown as { bulkNew?: Partial<Record<BillType, BillUse>>; bulkLike?: BillUse } | undefined;
    const [bulkNew, setBulkNew] = useState<Partial<Record<BillType, BillUse>>>(saved?.bulkNew ?? {});
    const [bulkLike, setBulkLike] = useState<BillUse>(saved?.bulkLike ?? 'skip');
    const [tab, setTab] = useState<BillTab>(summary.counts.lookalike > 0 ? 'lookalike' : summary.counts.new > 0 ? 'new' : 'same');
    const [type, setType] = useState<BillType | ''>('');
    const [search, setSearch] = useState('');
    const [page, setPage] = useState(1);
    const [data, setData] = useState<{ rows: BillRow[]; total: number; page: number; pages: number } | null>(null);
    const [saving, setSaving] = useState(false);
    const [error, setError] = useState('');
    const [confirm, setConfirm] = useState(false);
    const [reload, setReload] = useState(0);
    const period = (run.preview as unknown as { period?: { from: string; to: string } }).period;

    useEffect(() => {
        let stop = false;
        const t = setTimeout(() => {
            fetchBillRows(outletId, run.id, tab, type, search, page)
                .then((d) => { if (!stop) { setData(d); setError(''); } })
                .catch((e) => { if (!stop) setError(apiErrorMessage(e)); });
        }, search ? 300 : 0);
        return () => { stop = true; clearTimeout(t); };
    }, [outletId, run.id, tab, type, search, page, reload]);

    async function save(body: Parameters<typeof saveBillChoices>[2]) {
        setSaving(true);
        setError('');
        try {
            const r = await saveBillChoices(outletId, run.id, body);
            setSummary(r.books);
            setBulkNew(r.bulkNew);
            setBulkLike(r.bulkLike);
            setReload((n) => n + 1);
        } catch (e) {
            setError(apiErrorMessage(e, 'Your choice could not be saved.'));
        } finally {
            setSaving(false);
        }
    }

    const warning = gstWarning(summary);
    const shown = BILL_TYPES.filter((t) => summary.byType[t].new + summary.byType[t].lookalike + summary.byType[t].same > 0);
    return (
        <div className="space-y-5">
            <p className="text-sm text-slate-600">
                Marg company <b>{run.preview!.company}</b>{period ? <> · bills from {formatDay(period.from)} to {formatDay(period.to)}</> : null}.
                Bills MediFlow already has are left alone; nothing is deleted.
            </p>

            <section className="rounded-lg border overflow-hidden">
                <div className="overflow-x-auto">
                    <table className="w-full text-xs sm:text-sm">
                        <thead className="bg-muted/50 text-xs text-muted-foreground">
                            <tr>
                                <th className="text-left font-medium px-2 sm:px-3 py-2"></th>
                                <th className="text-right font-medium px-2 sm:px-3 py-2">Already here</th>
                                <th className="text-right font-medium px-2 sm:px-3 py-2">Look the same</th>
                                <th className="text-right font-medium px-2 sm:px-3 py-2">New</th>
                                <th className="text-right font-medium px-2 sm:px-3 py-2">Will be added</th>
                            </tr>
                        </thead>
                        <tbody>
                            {shown.map((t) => (
                                <tr key={t} className="border-t">
                                    <td className="px-2 sm:px-3 py-2">{BILL_WORDS[t].many}</td>
                                    <td className="px-2 sm:px-3 py-2 text-right tabular-nums text-muted-foreground">{summary.byType[t].same}</td>
                                    <td className="px-2 sm:px-3 py-2 text-right tabular-nums">{summary.byType[t].lookalike}</td>
                                    <td className="px-2 sm:px-3 py-2 text-right tabular-nums">{summary.byType[t].new}</td>
                                    <td className="px-2 sm:px-3 py-2 text-right tabular-nums font-semibold whitespace-nowrap">
                                        {summary.adds[t]}{summary.adds[t] ? <span className="block text-[11px] font-normal text-muted-foreground">{formatValue(summary.money[t], true)}</span> : null}
                                    </td>
                                </tr>
                            ))}
                        </tbody>
                    </table>
                </div>
            </section>

            {warning && (
                <div className="flex gap-3 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                    <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
                    <p>{warning} <span className="text-amber-800/80">MediFlow does not record which returns you filed: this is by the due date (11th of the next month). You can still add them.</span></p>
                </div>
            )}

            {summary.counts.lookalike > 0 && (
                <section className="rounded-lg border p-4 space-y-3">
                    <h3 className="text-base font-semibold">Bills that look the same ({summary.counts.lookalike})</h3>
                    <div className="grid gap-2 sm:grid-cols-2">
                        {(['skip', 'add'] as BillUse[]).map((b) => (
                            <button key={b} type="button" disabled={saving} onClick={() => save({ bulkLike: b, clearRows: true })}
                                className={cn('rounded-lg border px-3 py-2.5 text-sm text-left', bulkLike === b ? 'border-primary bg-primary/10 font-medium' : 'hover:bg-muted')}>
                                {b === 'skip' ? 'Skip all of them' : 'Add all of them'}
                                <span className="block text-xs text-muted-foreground font-normal">{b === 'skip' ? 'The safe choice (default): nothing is counted twice' : 'Only if MediFlow\'s bills are different sales'}</span>
                            </button>
                        ))}
                    </div>
                    <p className="text-xs text-muted-foreground">This holds for this import only. You can still change any single bill in the list.</p>
                </section>
            )}

            <section className="space-y-3">
                <div className="flex gap-1.5 overflow-x-auto no-scrollbar pb-1">
                    {BILL_TABS.map((t) => {
                        const n = t.id === 'changes' ? summary.changes : summary.counts[t.id];
                        if (t.id !== 'changes' && n === 0) return null;
                        return (
                            <button key={t.id} type="button" onClick={() => { setTab(t.id); setPage(1); }}
                                className={cn('shrink-0 rounded-full border px-3 py-1.5 text-sm whitespace-nowrap', tab === t.id ? 'bg-primary text-primary-foreground border-primary' : 'hover:bg-muted')}>
                                {t.label} <span className="tabular-nums">({n})</span>
                            </button>
                        );
                    })}
                </div>
                <div className="flex gap-1.5 overflow-x-auto no-scrollbar">
                    {(['', ...shown] as (BillType | '')[]).map((t) => (
                        <button key={t || 'all'} type="button" onClick={() => { setType(t); setPage(1); }}
                            className={cn('shrink-0 rounded-md border px-2.5 py-1 text-xs', type === t ? 'border-primary bg-primary/10 font-medium' : 'hover:bg-muted')}>
                            {t ? BILL_WORDS[t].many : 'All'}
                        </button>
                    ))}
                </div>
                {tab === 'new' && type && summary.byType[type].new > 0 && (
                    <div className="flex flex-wrap gap-2">
                        {(['add', 'skip'] as BillUse[]).map((u) => (
                            <Button key={u} variant={(bulkNew[type] ?? 'add') === u ? 'default' : 'outline'} size="sm" disabled={saving}
                                onClick={() => save({ bulkNew: { [type]: u }, clearRows: true })}>
                                {u === 'add' ? `Add all new ${BILL_WORDS[type].many.toLowerCase()}` : `Add no new ${BILL_WORDS[type].many.toLowerCase()}`}
                            </Button>
                        ))}
                    </div>
                )}
                <p className="text-sm text-muted-foreground">{BILL_TABS.find((t) => t.id === tab)?.hint}</p>
                <div className="relative">
                    <Search className="w-4 h-4 absolute left-2.5 top-2.5 text-muted-foreground" />
                    <Input value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} placeholder="Find by bill number or party" className="pl-8 h-9" />
                </div>
                {error && <ErrorBox text={error} />}
                {!data && <p className="text-sm text-muted-foreground flex gap-2"><Loader2 className="w-4 h-4 animate-spin" /> Loading…</p>}
                {data && (
                    <ul className="space-y-2">
                        {data.rows.map((r) => <BillCard key={r.key} row={r} saving={saving} onChoose={(use) => save({ rows: { [r.key]: { use } } })} />)}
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
                    {summary.changes > 0
                        ? <><b>{summary.changes}</b> will be added{summary.money.sale ? <> · sales {formatValue(summary.money.sale, true)}</> : null}{summary.money.purchase ? <> · purchases {formatValue(summary.money.purchase, true)}</> : null}</>
                        : <span className="text-muted-foreground">Nothing will be added: MediFlow already has these, or you chose to skip them.</span>}
                </p>
                <Button className="w-full sm:w-auto" disabled={summary.changes === 0 || saving} onClick={() => setConfirm(true)}>
                    Add the bills <ArrowRight className="w-4 h-4 ml-2" />
                </Button>
            </div>

            <ConfirmBills open={confirm} onClose={() => setConfirm(false)} outletName={outletName} summary={summary} warning={warning}
                onConfirm={async (payload) => {
                    const r = await applyImport(outletId, run.id, payload);
                    setConfirm(false);
                    onRun(r);
                    if (r.status === 'done') onDone();
                }} />
        </div>
    );
}

function Side({ title, s }: { title: string; s?: BillSide }) {
    return (
        <div className="rounded-md bg-muted/50 px-2.5 py-1.5 min-w-0 text-sm">
            <span className="block text-[11px] uppercase tracking-wide text-muted-foreground">{title}</span>
            {s ? (
                <>
                    <b>{s.number}</b> · {formatDay(s.date)}{s.time ? ` ${s.time}` : ''}
                    <span className="block break-words">{s.party || <i className="text-muted-foreground">counter bill</i>}</span>
                    <span className="block font-semibold">{formatValue(s.amount, true)}</span>
                    {s.items.length > 0 && (
                        <span className="block text-xs text-muted-foreground break-words">{s.items.join(', ').toLowerCase()}{s.itemCount > s.items.length ? ` +${s.itemCount - s.items.length} more` : ''}</span>
                    )}
                </>
            ) : <span className="text-muted-foreground">Not here</span>}
        </div>
    );
}

function BillCard({ row, saving, onChoose }: { row: BillRow; saving: boolean; onChoose: (use: BillUse) => void }) {
    const current = row.choice?.use ?? null;
    return (
        <li className="rounded-lg border p-3 space-y-2.5">
            <div className="flex flex-wrap items-baseline gap-x-2">
                <span className="font-semibold">{BILL_WORDS[row.type].one} {row.number}</span>
                <span className="text-xs text-muted-foreground">{row.kind === 'lookalike' ? 'Looks the same as a MediFlow bill' : row.kind === 'new' ? 'New in Marg' : 'Already in MediFlow'}</span>
                {row.gstFiled && row.kind !== 'same' && <span className="text-[11px] rounded bg-amber-100 text-amber-900 px-1.5">GST month probably filed</span>}
            </div>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                <Side title="Marg" s={row} />
                <Side title="MediFlow" s={row.mediflow} />
            </div>
            {row.kind !== 'same' && (
                <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={`What to do with ${row.number}`}>
                    {(['skip', 'add'] as BillUse[]).map((u) => (
                        <button key={u} type="button" role="radio" aria-checked={current === u} disabled={saving} onClick={() => onChoose(u)}
                            className={cn('rounded-full border px-3 py-1.5 text-xs sm:text-sm', current === u ? 'border-primary bg-primary text-primary-foreground' : 'hover:bg-muted')}>
                            {u === 'skip' ? (row.kind === 'lookalike' ? 'Same bill: skip' : "Don't add") : (row.kind === 'lookalike' ? 'Different sale: add it' : 'Add')}
                        </button>
                    ))}
                </div>
            )}
        </li>
    );
}

function ConfirmBills({ open, onClose, outletName, summary, warning, onConfirm }: {
    open: boolean; onClose: () => void; outletName: string; summary: BillsSummary; warning: string;
    onConfirm: (p: { confirm: string; password: string; acceptOpenIssues: boolean }) => Promise<void>;
}) {
    const [name, setName] = useState('');
    const [password, setPassword] = useState('');
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    useEffect(() => { if (open) { setName(''); setPassword(''); setError(''); } }, [open]);
    const ready = name === outletName && password.length > 0 && !busy;
    async function submit() {
        setBusy(true);
        setError('');
        try {
            await onConfirm({ confirm: name, password, acceptOpenIssues: false });
        } catch (e) {
            setError(apiErrorMessage(e, 'The update could not start.'));
        } finally {
            setBusy(false);
        }
    }
    const parts = BILL_TYPES.filter((t) => summary.adds[t] > 0).map((t) => `${summary.adds[t]} ${BILL_WORDS[t].many.toLowerCase()}`);
    return (
        <ModalShell open={open} onClose={onClose} title="Add the bills" size="sm"
            footer={<>
                <Button className="flex-1" disabled={!ready} onClick={submit}>{busy && <Loader2 className="w-4 h-4 mr-2 animate-spin" />} Add the bills</Button>
                <Button variant="outline" onClick={onClose}>Cancel</Button>
            </>}>
            <ModalSection title="What happens">
                <p className="text-sm text-slate-600">
                    Added to {outletName}: <b>{parts.join(', ')}</b>. Balances of the customers, suppliers and ledgers they touch are updated.
                    Stock does not change (use &quot;Update stock&quot; for that). Nothing is deleted.
                </p>
                {warning && <p className="text-sm text-amber-800 mt-2">{warning}</p>}
            </ModalSection>
            <ModalSection title="Confirm">
                <div className="space-y-3">
                    <div className="space-y-1">
                        <Label htmlFor="bu-confirm-name">Type the outlet name: <b>{outletName}</b></Label>
                        <Input id="bu-confirm-name" value={name} autoComplete="off" onChange={(e) => setName(e.target.value)} />
                    </div>
                    <div className="space-y-1">
                        <Label htmlFor="bu-confirm-password">Your password</Label>
                        <Input id="bu-confirm-password" type="password" value={password} autoComplete="current-password"
                            onChange={(e) => setPassword(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && ready) submit(); }} />
                    </div>
                    {error && <p className="text-sm text-red-700" role="alert">{error}</p>}
                </div>
            </ModalSection>
        </ModalShell>
    );
}

function Done({ run }: { run: ImportRun }) {
    const r = (run.preview as unknown as { result?: { added: Partial<Record<BillType, number>>; renumbered: string[]; customersCreated?: number } })?.result;
    if (!r) return null;
    const parts = BILL_TYPES.filter((t) => r.added[t]).map((t) => `${r.added[t]} ${BILL_WORDS[t].many.toLowerCase()}`);
    return (
        <div className="rounded-lg border border-emerald-300 bg-emerald-50 p-4 flex gap-3 text-emerald-900">
            <CheckCircle2 className="w-5 h-5 shrink-0" />
            <div className="text-sm space-y-1">
                <p><b>Bills added</b> on {formatDay(run.appliedAt)} by {run.appliedBy || 'you'}: {parts.join(', ')}.</p>
                {r.customersCreated ? <p>{r.customersCreated} new customer(s) made from the mobile numbers on the bills.</p> : null}
                {r.renumbered.length > 0 && <p>{r.renumbered.length} number(s) were already used in MediFlow and got a suffix (e.g. {r.renumbered[0]}).</p>}
                <p>Nothing was deleted.</p>
            </div>
        </div>
    );
}
