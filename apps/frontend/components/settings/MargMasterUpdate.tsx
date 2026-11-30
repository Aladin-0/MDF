'use client';

import { useEffect, useState } from 'react';
import { ArrowRight, CheckCircle2, Loader2, Search, Upload, XCircle } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { ModalShell, ModalSection } from '@/components/shared/ModalShell';
import { apiErrorMessage } from '@/lib/apiError';
import { cn } from '@/lib/utils';
import { applyImport, formatDay, isRunning, uploadMargFiles, type ImportRun, type ImportState } from '@/lib/margImport';
import {
    DIFFER_LABELS, MASTER_TABS, TYPE_WORDS, fetchMasterRows, masterOptions, openingText, saveMasterChoices,
    type MasterRow, type MasterSummary, type MasterTab, type MasterType, type MasterUse,
} from '@/lib/margMasterUpdate';

const TYPES: MasterType[] = ['customer', 'supplier', 'ledger', 'product'];

/**
 * "Update customers & products": the new customers, suppliers, ledgers and products of Marg's master file are added to an
 * outlet that already works in MediFlow. Nothing is deleted and no balance changes; every choice is saved at once.
 */
export function MargMasterUpdate({ outletId, outletName, state, run, onRun, onDone }: {
    outletId: string; outletName: string; state: ImportState; run: ImportRun | null;
    onRun: (r: ImportRun) => void; onDone: () => void;
}) {
    const [master, setMaster] = useState<File | undefined>();
    const [sending, setSending] = useState(false);
    const [error, setError] = useState('');

    async function compare() {
        if (!master) return;
        setSending(true);
        setError('');
        try {
            onRun(await uploadMargFiles(outletId, { master }, 'update_master'));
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
                        <p className="font-medium">{run.status === 'importing' ? 'Adding…' : 'Comparing Marg with MediFlow…'}</p>
                        <p className="text-sm text-muted-foreground">{run.progress || 'Waiting to start'}. This takes a few seconds.</p>
                    </div>
                </div>
            )}
            {run?.status === 'failed' && <ErrorBox text={`It did not work. Nothing was changed. ${run.error}`} />}
            {run?.status === 'done' && <Done run={run} />}
            {run?.status === 'checked' && run.preview?.master && (
                <Review outletId={outletId} outletName={outletName} run={run} onRun={onRun} onDone={onDone} />
            )}
            {(!run || !isRunning(run.status)) && (
                <section className="rounded-lg border p-4 space-y-4">
                    <h3 className="text-base font-semibold">{run ? 'Compare another master file' : 'Step 1: choose Marg\'s master file'}</h3>
                    <div className="space-y-1 max-w-md">
                        <Label htmlFor="upd-master-file">Master file (.xml)</Label>
                        <Input id="upd-master-file" type="file" accept=".xml,.zip,.gz" className="text-xs" onChange={(e) => setMaster(e.target.files?.[0])} />
                        <p className="text-[11px] text-muted-foreground">Marg: All Masters export (customers, suppliers, ledgers, products)</p>
                    </div>
                    <Button className="w-full sm:w-auto" disabled={!master || sending || state.busy} onClick={compare}>
                        {sending ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Upload className="w-4 h-4 mr-2" />} Compare with MediFlow
                    </Button>
                    <p className="text-xs text-muted-foreground">Comparing changes nothing. You see everything first.</p>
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
    const [summary, setSummary] = useState<MasterSummary>(run.preview!.master!);
    const saved = run.choices as unknown as { bulkNew?: Partial<Record<MasterType, 'add' | 'skip'>>; bulkDiffer?: 'keep' | 'marg' | 'fill' } | undefined;
    const [bulkNew, setBulkNew] = useState<Partial<Record<MasterType, 'add' | 'skip'>>>(saved?.bulkNew ?? {});
    const [bulkDiffer, setBulkDiffer] = useState<'keep' | 'marg' | 'fill'>(saved?.bulkDiffer ?? 'keep');
    const [tab, setTab] = useState<MasterTab>(summary.needChoice > 0 ? 'needs' : summary.counts.new > 0 ? 'new' : summary.counts.differ > 0 ? 'differ' : 'same');
    const [type, setType] = useState<MasterType | ''>('');
    const [search, setSearch] = useState('');
    const [page, setPage] = useState(1);
    const [data, setData] = useState<{ rows: MasterRow[]; total: number; page: number; pages: number } | null>(null);
    const [saving, setSaving] = useState(false);
    const [error, setError] = useState('');
    const [confirm, setConfirm] = useState(false);
    const [reload, setReload] = useState(0);

    useEffect(() => {
        let stop = false;
        const t = setTimeout(() => {
            fetchMasterRows(outletId, run.id, tab, type, search, page)
                .then((d) => { if (!stop) { setData(d); setError(''); } })
                .catch((e) => { if (!stop) setError(apiErrorMessage(e)); });
        }, search ? 300 : 0);
        return () => { stop = true; clearTimeout(t); };
    }, [outletId, run.id, tab, type, search, page, reload]);

    async function save(body: Parameters<typeof saveMasterChoices>[2]) {
        setSaving(true);
        setError('');
        try {
            const r = await saveMasterChoices(outletId, run.id, body);
            setSummary(r.master);
            setBulkNew(r.bulkNew);
            setBulkDiffer(r.bulkDiffer);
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
                Marg company <b>{run.preview!.company}</b>. Nothing in MediFlow is deleted and no balance changes; only what you choose is added or updated.
            </p>

            <section className="rounded-lg border overflow-hidden">
                <table className="w-full text-xs sm:text-sm">
                    <thead className="bg-muted/50 text-xs text-muted-foreground">
                        <tr>
                            <th className="text-left font-medium px-2 sm:px-3 py-2"></th>
                            <th className="text-right font-medium px-2 sm:px-3 py-2">New in Marg</th>
                            <th className="text-right font-medium px-2 sm:px-3 py-2">Will be added</th>
                            <th className="text-left font-medium px-2 sm:px-3 py-2 hidden sm:table-cell">All new ones</th>
                        </tr>
                    </thead>
                    <tbody>
                        {TYPES.map((t) => {
                            const n = summary.byType[t].new;
                            const on = bulkNew[t] ?? 'add';
                            return (
                                <tr key={t} className="border-t">
                                    <td className="px-2 sm:px-3 py-2">{TYPE_WORDS[t].many}</td>
                                    <td className="px-2 sm:px-3 py-2 text-right tabular-nums text-muted-foreground">{n}</td>
                                    <td className="px-2 sm:px-3 py-2 text-right tabular-nums font-semibold">{summary.adds[t]}</td>
                                    <td className="px-2 sm:px-3 py-2 hidden sm:table-cell">
                                        {n > 0 && (
                                            <span className="inline-flex gap-1">
                                                {(['add', 'skip'] as const).map((u) => (
                                                    <button key={u} type="button" disabled={saving} onClick={() => save({ bulkNew: { [t]: u }, clearRows: true })}
                                                        className={cn('rounded-full border px-2.5 py-0.5 text-xs', on === u ? 'bg-primary text-primary-foreground border-primary' : 'hover:bg-muted')}>
                                                        {u === 'add' ? 'Add all' : 'Add none'}
                                                    </button>
                                                ))}
                                            </span>
                                        )}
                                    </td>
                                </tr>
                            );
                        })}
                        <tr className="border-t">
                            <td className="px-2 sm:px-3 py-2">Details updated</td>
                            <td className="px-2 sm:px-3 py-2 text-right tabular-nums text-muted-foreground">{summary.counts.differ}</td>
                            <td className="px-2 sm:px-3 py-2 text-right tabular-nums font-semibold">{summary.updates}</td>
                            <td className="hidden sm:table-cell" />
                        </tr>
                    </tbody>
                </table>
            </section>

            {summary.counts.differ > 0 && (
                <section className="rounded-lg border p-4 space-y-3">
                    <h3 className="text-base font-semibold">Where a detail differs (GSTIN, address, HSN, GST, company…)</h3>
                    <div className="grid gap-2 sm:grid-cols-3">
                        {(Object.keys(DIFFER_LABELS) as ('keep' | 'marg' | 'fill')[]).map((b) => (
                            <button key={b} type="button" disabled={saving} onClick={() => save({ bulkDiffer: b, clearRows: true })}
                                className={cn('rounded-lg border px-3 py-2.5 text-sm text-left', bulkDiffer === b ? 'border-primary bg-primary/10 font-medium' : 'hover:bg-muted')}>
                                {DIFFER_LABELS[b]}{b === 'keep' && <span className="block text-xs text-muted-foreground font-normal">The safe choice (default)</span>}
                            </button>
                        ))}
                    </div>
                </section>
            )}
            <div className="sm:hidden flex flex-wrap gap-2">
                {TYPES.filter((t) => summary.byType[t].new > 0).map((t) => (
                    <Button key={t} variant="outline" size="sm" disabled={saving} onClick={() => save({ bulkNew: { [t]: (bulkNew[t] ?? 'add') === 'add' ? 'skip' : 'add' }, clearRows: true })}>
                        {(bulkNew[t] ?? 'add') === 'add' ? `Add no new ${TYPE_WORDS[t].many.toLowerCase()}` : `Add all new ${TYPE_WORDS[t].many.toLowerCase()}`}
                    </Button>
                ))}
            </div>

            <section className="space-y-3">
                <div className="flex gap-1.5 overflow-x-auto no-scrollbar pb-1">
                    {MASTER_TABS.map((t) => {
                        const n = t.id === 'changes' ? summary.changes : t.id === 'needs' ? summary.needChoice : summary.counts[t.id];
                        if (t.id !== 'changes' && n === 0) return null;
                        return (
                            <button key={t.id} type="button" onClick={() => { setTab(t.id); setPage(1); }}
                                className={cn('shrink-0 rounded-full border px-3 py-1.5 text-sm whitespace-nowrap',
                                    tab === t.id ? 'bg-primary text-primary-foreground border-primary' : t.id === 'needs' ? 'border-amber-400 bg-amber-50 text-amber-900' : 'hover:bg-muted')}>
                                {t.label} <span className="tabular-nums">({n})</span>
                            </button>
                        );
                    })}
                </div>
                <div className="flex gap-1.5 overflow-x-auto no-scrollbar">
                    {(['', ...TYPES] as (MasterType | '')[]).map((t) => (
                        <button key={t || 'all'} type="button" onClick={() => { setType(t); setPage(1); }}
                            className={cn('shrink-0 rounded-md border px-2.5 py-1 text-xs', type === t ? 'border-primary bg-primary/10 font-medium' : 'hover:bg-muted')}>
                            {t ? TYPE_WORDS[t].many : 'All'}
                        </button>
                    ))}
                </div>
                <p className="text-sm text-muted-foreground">{MASTER_TABS.find((t) => t.id === tab)?.hint}</p>
                <div className="relative">
                    <Search className="w-4 h-4 absolute left-2.5 top-2.5 text-muted-foreground" />
                    <Input value={search} onChange={(e) => { setSearch(e.target.value); setPage(1); }} placeholder="Find by name" className="pl-8 h-9" />
                </div>
                {error && <ErrorBox text={error} />}
                {!data && <p className="text-sm text-muted-foreground flex gap-2"><Loader2 className="w-4 h-4 animate-spin" /> Loading…</p>}
                {data && (
                    <ul className="space-y-2">
                        {data.rows.map((r) => <MasterCard key={r.key} row={r} saving={saving} onChoose={(use) => save({ rows: { [r.key]: { use } } })} />)}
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
                        ? <span className="text-amber-800"><b>{summary.needChoice}</b> in &quot;Needs your choice&quot; must be decided first.</span>
                        : summary.changes > 0
                            ? <><b>{Object.values(summary.adds).reduce((a, b) => a + b, 0)}</b> will be added, <b>{summary.updates}</b> updated.</>
                            : <span className="text-muted-foreground">Nothing will change: everything is kept as it is in MediFlow.</span>}
                </p>
                <Button className="w-full sm:w-auto" disabled={!ready || saving} onClick={() => setConfirm(true)}>
                    Add and update <ArrowRight className="w-4 h-4 ml-2" />
                </Button>
            </div>

            <ConfirmMaster open={confirm} onClose={() => setConfirm(false)} outletName={outletName} summary={summary}
                onConfirm={async (payload) => {
                    const r = await applyImport(outletId, run.id, payload);
                    setConfirm(false);
                    onRun(r);
                    if (r.status === 'done') onDone();
                }} />
        </div>
    );
}

const KIND_WORDS: Record<string, string> = { new: 'New in Marg', lookalike: 'May be the same', differ: 'Details differ', same: 'Same' };

function MasterCard({ row, saving, onChoose }: { row: MasterRow; saving: boolean; onChoose: (use: MasterUse) => void }) {
    const options = masterOptions(row);
    const current = row.choice?.use ?? null;
    const isProduct = row.type === 'product';
    return (
        <li className={cn('rounded-lg border p-3 space-y-2.5', !current && 'border-amber-400 bg-amber-50/40')}>
            <div className="flex flex-wrap items-baseline gap-x-2">
                <span className="font-semibold">{row.name}</span>
                <span className="text-[11px] rounded bg-muted px-1.5">{TYPE_WORDS[row.type].one}</span>
                <span className="text-xs text-muted-foreground">{KIND_WORDS[row.kind]}{row.why ? ` · ${row.why}` : ''}</span>
            </div>
            {(row.kind === 'new' || row.kind === 'lookalike') && (
                <div className="grid grid-cols-2 gap-2 text-sm">
                    <div className="rounded-md bg-muted/50 px-2.5 py-1.5 min-w-0">
                        <span className="block text-[11px] uppercase tracking-wide text-muted-foreground">MediFlow</span>
                        {row.mediflowName
                            ? <><b className="break-words">{row.mediflowName}</b><span className="block text-xs text-muted-foreground">{row.mediflowGroup || row.mediflowWhat}{row.mediflowBalance ? ` · balance ${openingText(Math.abs(row.mediflowBalance), undefined)}` : ''}</span></>
                            : <span className="text-muted-foreground">Not here</span>}
                    </div>
                    <div className="rounded-md bg-muted/50 px-2.5 py-1.5 min-w-0">
                        <span className="block text-[11px] uppercase tracking-wide text-muted-foreground">Marg</span>
                        <b className="break-words">{row.name}</b>
                        <span className="block text-xs text-muted-foreground">
                            {isProduct ? [row.pack, row.marg.hsn && `HSN ${row.marg.hsn}`, row.marg.gst && `GST ${row.marg.gst}`].filter(Boolean).join(' · ')
                                : `${row.group}${row.opening ? ` · opening ${openingText(row.opening, row.openingSide)}` : ''}${row.marg.gstin ? ` · ${row.marg.gstin}` : ''}`}
                        </span>
                    </div>
                </div>
            )}
            {row.kind === 'differ' && row.diffs && (
                <div className="rounded-md border overflow-hidden text-xs sm:text-sm">
                    <div className="grid grid-cols-[6rem_1fr_1fr] bg-muted/50 text-[11px] uppercase tracking-wide text-muted-foreground">
                        <span className="px-2 py-1" /><span className="px-2 py-1">MediFlow</span><span className="px-2 py-1">Marg</span>
                    </div>
                    {row.diffs.map((d) => (
                        <div key={d.field} className="grid grid-cols-[6rem_1fr_1fr] border-t">
                            <span className="px-2 py-1 text-muted-foreground">{d.label}</span>
                            <span className="px-2 py-1 break-words">{d.mediflow || <i className="text-muted-foreground">empty</i>}</span>
                            <span className="px-2 py-1 break-words">{d.marg}</span>
                        </div>
                    ))}
                </div>
            )}
            {row.note && <p className="text-xs text-muted-foreground">{row.note}</p>}
            {options.length > 0 && (
                <div className="flex flex-wrap gap-2" role="radiogroup" aria-label={`What to do with ${row.name}`}>
                    {options.map((o) => (
                        <button key={o.use} type="button" role="radio" aria-checked={current === o.use} disabled={saving} onClick={() => onChoose(o.use)}
                            className={cn('rounded-full border px-3 py-1.5 text-xs sm:text-sm', current === o.use ? 'border-primary bg-primary text-primary-foreground' : 'hover:bg-muted')}>
                            {o.label}
                        </button>
                    ))}
                </div>
            )}
        </li>
    );
}

function ConfirmMaster({ open, onClose, outletName, summary, onConfirm }: {
    open: boolean; onClose: () => void; outletName: string; summary: MasterSummary;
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
    const added = TYPES.filter((t) => summary.adds[t] > 0).map((t) => `${summary.adds[t]} ${TYPE_WORDS[t].many.toLowerCase()}`);
    return (
        <ModalShell open={open} onClose={onClose} title="Add and update" size="sm"
            footer={<>
                <Button className="flex-1" disabled={!ready} onClick={submit}>{busy && <Loader2 className="w-4 h-4 mr-2 animate-spin" />} Add and update</Button>
                <Button variant="outline" onClick={onClose}>Cancel</Button>
            </>}>
            <ModalSection title="What happens">
                <p className="text-sm text-slate-600">
                    {added.length ? <>Added to {outletName}: <b>{added.join(', ')}</b>. </> : null}
                    {summary.updates ? <><b>{summary.updates}</b> get Marg&apos;s details. </> : null}
                    Nothing is deleted and no balance changes. New ledgers start with Marg&apos;s 1 April opening balance.
                </p>
            </ModalSection>
            <ModalSection title="Confirm">
                <div className="space-y-3">
                    <div className="space-y-1">
                        <Label htmlFor="mu-confirm-name">Type the outlet name: <b>{outletName}</b></Label>
                        <Input id="mu-confirm-name" value={name} autoComplete="off" onChange={(e) => setName(e.target.value)} />
                    </div>
                    <div className="space-y-1">
                        <Label htmlFor="mu-confirm-password">Your password</Label>
                        <Input id="mu-confirm-password" type="password" value={password} autoComplete="current-password"
                            onChange={(e) => setPassword(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && ready) submit(); }} />
                    </div>
                    {error && <p className="text-sm text-red-700" role="alert">{error}</p>}
                </div>
            </ModalSection>
        </ModalShell>
    );
}

function Done({ run }: { run: ImportRun }) {
    const r = (run.preview as unknown as { result?: Record<string, number> })?.result;
    if (!r) return null;
    const parts = [['customers', 'customers'], ['suppliers', 'suppliers'], ['ledgers', 'other ledgers'], ['products', 'products']]
        .filter(([k]) => r[k]).map(([k, w]) => `${r[k]} ${w}`);
    return (
        <div className="rounded-lg border border-emerald-300 bg-emerald-50 p-4 flex gap-3 text-emerald-900">
            <CheckCircle2 className="w-5 h-5 shrink-0" />
            <div className="text-sm space-y-1">
                <p><b>Done</b> on {formatDay(run.appliedAt)} by {run.appliedBy || 'you'}.</p>
                <p>{parts.length ? `Added: ${parts.join(', ')}. ` : ''}{r.updated ? `${r.updated} updated with Marg's details. ` : ''}Nothing was deleted; no balance changed.</p>
            </div>
        </div>
    );
}
