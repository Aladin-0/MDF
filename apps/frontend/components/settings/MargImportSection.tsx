'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, ChevronDown, Download, FileUp, Loader2, Lock, Upload, XCircle } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { ModalShell, ModalSection } from '@/components/shared/ModalShell';
import { useOutletId } from '@/hooks/useOutletId';
import { useToast } from '@/hooks/use-toast';
import { apiErrorMessage } from '@/lib/apiError';
import { cn } from '@/lib/utils';
import {
    COMPARE, FILE_HELP, applyImport, blockingIssueCount, downloadImportFile, fetchImportRun, fetchImportState,
    formatDay, formatValue, isRunning, resumableRun, uploadAnswers, uploadMargFiles,
    type DownloadKind, type FileKind, type ImportRun, type ImportState, type Preview,
} from '@/lib/margImport';
import { SettingsSectionHeader } from './SettingsSectionHeader';

const POLL_MS = 2000;
const KINDS: FileKind[] = ['master', 'daybook', 'stock'];

/**
 * Settings -> Import from Marg (super admin only). Upload the three Marg files, review what would be loaded next to
 * what MediFlow has now, then import. Nothing is saved until "Import" is confirmed with the outlet's name and password.
 */
export function MargImportSection() {
    const outletId = useOutletId();
    const { toast } = useToast();
    const [state, setState] = useState<ImportState | null>(null);
    const [run, setRun] = useState<ImportRun | null>(null);
    const [chosen, setChosen] = useState<Partial<Record<FileKind, File>>>({});
    const [sending, setSending] = useState(false);
    const [error, setError] = useState('');
    const [confirmOpen, setConfirmOpen] = useState(false);

    const loadState = useCallback(async () => {
        if (!outletId) return;
        try {
            const s = await fetchImportState(outletId);
            setState(s);
            // pick up a check that is still running or waiting to be imported (e.g. after a page reload)
            const open = resumableRun(s);
            if (open) setRun(await fetchImportRun(outletId, open.id));
        } catch (e) {
            setError(apiErrorMessage(e, 'Could not load the import screen.'));
        }
    }, [outletId]);

    useEffect(() => { setRun(null); setState(null); loadState(); }, [loadState]);

    // poll while the server works on the run
    const running = isRunning(run?.status);
    const runId = run?.id;
    const timer = useRef<ReturnType<typeof setTimeout>>();
    useEffect(() => {
        if (!running || !runId || !outletId) return;
        let stop = false;
        const tick = async () => {
            try {
                const r = await fetchImportRun(outletId, runId);
                if (stop) return;
                setRun(r);
                if (!isRunning(r.status)) {
                    loadState();
                    if (r.status === 'done') toast({ title: 'Import finished', description: 'The Marg data is now in MediFlow.' });
                    return;
                }
            } catch { /* a missed poll is retried */ }
            if (!stop) timer.current = setTimeout(tick, POLL_MS);
        };
        timer.current = setTimeout(tick, POLL_MS);
        return () => { stop = true; clearTimeout(timer.current); };
    }, [running, runId, outletId, loadState, toast]);

    async function check() {
        if (!KINDS.every((k) => chosen[k])) return;
        setSending(true);
        setError('');
        try {
            const r = await uploadMargFiles(outletId, chosen as Record<FileKind, File>);
            setRun(r);
            setChosen({});
        } catch (e) {
            setError(apiErrorMessage(e, 'The files could not be sent.'));
        } finally {
            setSending(false);
        }
    }

    async function sendAnswers(file: File) {
        if (!run) return;
        setSending(true);
        setError('');
        try {
            setRun(await uploadAnswers(outletId, run.id, file));
            toast({ title: 'Answers read', description: 'The files are checked again with the shop\'s answers.' });
        } catch (e) {
            setError(apiErrorMessage(e, 'The form could not be read.'));
        } finally {
            setSending(false);
        }
    }

    async function download(kind: DownloadKind) {
        if (!run) return;
        try {
            await downloadImportFile(outletId, run.id, kind);
        } catch (e) {
            toast({ title: 'Download failed', description: apiErrorMessage(e), variant: 'destructive' });
        }
    }

    const locked = state?.locked || run?.preview?.locked || '';
    const showPicker = !locked && (!run || run.status === 'done' || run.status === 'failed' || run.status === 'checked');

    return (
        <div>
            <SettingsSectionHeader
                icon={<FileUp />}
                title="Import from Marg"
                description="Load stock, customers, suppliers, ledgers and this year's bills from Marg. You see everything before anything is saved."
            />

            {!state && !error && <p className="text-sm text-muted-foreground flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" /> Loading…</p>}

            {state && (
                <div className="space-y-6">
                    {state.linkedCompany && (
                        <p className="text-sm text-slate-600">
                            {state.outlet.name} is linked to the Marg company <b>{state.linkedCompany}</b>. Only files of that company are accepted.
                        </p>
                    )}

                    {locked && (
                        <div className="flex gap-3 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                            <Lock className="w-4 h-4 mt-0.5 shrink-0" />
                            <p>{locked}</p>
                        </div>
                    )}

                    {error && (
                        <div className="flex gap-3 rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-800" role="alert">
                            <XCircle className="w-4 h-4 mt-0.5 shrink-0" />
                            <p>{error}</p>
                        </div>
                    )}

                    {run && <RunPanel run={run} outletName={state.outlet.name} sending={sending}
                        onImport={() => setConfirmOpen(true)} onDownload={download} onAnswers={sendAnswers} canImport={!locked} />}

                    {showPicker && (
                        <section className="rounded-lg border p-4 space-y-4">
                            <h3 className="text-sm font-semibold text-muted-foreground uppercase tracking-wide">
                                {run ? 'Check new files' : 'Step 1: choose the three Marg files'}
                            </h3>
                            <div className="grid gap-3 sm:grid-cols-3">
                                {KINDS.map((k) => (
                                    <div key={k} className="space-y-1 min-w-0">
                                        <Label htmlFor={`marg-${k}`}>{FILE_HELP[k].label}</Label>
                                        <Input id={`marg-${k}`} type="file" accept={FILE_HELP[k].accept} className="text-xs"
                                            onChange={(e) => setChosen((c) => ({ ...c, [k]: e.target.files?.[0] }))} />
                                        <p className="text-[11px] text-muted-foreground truncate">{chosen[k]?.name ?? FILE_HELP[k].hint}</p>
                                    </div>
                                ))}
                            </div>
                            <Button className="w-full sm:w-auto" disabled={sending || state.busy || !KINDS.every((k) => chosen[k])} onClick={check}>
                                {sending ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Upload className="w-4 h-4 mr-2" />}
                                Check files
                            </Button>
                            <p className="text-xs text-muted-foreground">Checking changes nothing. It shows what would be loaded.</p>
                        </section>
                    )}

                    <History runs={state.runs} />
                </div>
            )}

            {run && run.preview && state && (
                <ConfirmImport open={confirmOpen} onClose={() => setConfirmOpen(false)} outletName={state.outlet.name}
                    preview={run.preview}
                    onConfirm={async (payload) => {
                        const r = await applyImport(outletId, run.id, payload);
                        setConfirmOpen(false);
                        setRun(r);
                        if (r.status === 'done') {
                            toast({ title: 'Import finished', description: 'The Marg data is now in MediFlow.' });
                            loadState();
                        }
                    }} />
            )}
        </div>
    );
}

function RunPanel({ run, outletName, sending, canImport, onImport, onDownload, onAnswers }: {
    run: ImportRun; outletName: string; sending: boolean; canImport: boolean;
    onImport: () => void; onDownload: (k: DownloadKind) => void; onAnswers: (f: File) => void;
}) {
    if (isRunning(run.status)) {
        return (
            <div className="rounded-lg border p-4 flex items-start gap-3">
                <Loader2 className="w-5 h-5 animate-spin text-primary shrink-0" />
                <div className="min-w-0">
                    <p className="font-medium">{run.status === 'importing' ? `Importing into ${outletName}…` : 'Checking the files…'}</p>
                    <p className="text-sm text-muted-foreground">{run.progress || 'Waiting to start'}. This takes a few minutes; you can leave this page open.</p>
                </div>
            </div>
        );
    }
    if (run.status === 'failed') {
        return (
            <div className="rounded-lg border border-red-300 bg-red-50 p-4 flex gap-3 text-red-800" role="alert">
                <XCircle className="w-5 h-5 shrink-0" />
                <div><p className="font-medium">It did not work. Nothing was changed.</p><p className="text-sm">{run.error}</p></div>
            </div>
        );
    }
    const p = run.preview;
    return (
        <div className="space-y-4">
            {run.status === 'done' && (
                <div className="rounded-lg border border-emerald-300 bg-emerald-50 p-4 flex gap-3 text-emerald-900">
                    <CheckCircle2 className="w-5 h-5 shrink-0" />
                    <p className="text-sm"><b>Imported</b> on {formatDay(run.appliedAt)} by {run.appliedBy || 'you'}. The figures below are what was loaded.</p>
                </div>
            )}
            {p && <PreviewPanel preview={p} done={run.status === 'done'} />}
            {p && (
                <section className="rounded-lg border p-4 space-y-3">
                    <h3 className="text-sm font-semibold text-muted-foreground uppercase tracking-wide">Lists for the shop and the accountant</h3>
                    <div className="flex flex-col sm:flex-row flex-wrap gap-2">
                        {p.problems.questions > 0 && (
                            <Button variant="outline" className="w-full sm:w-auto" onClick={() => onDownload('shop')}>
                                <Download className="w-4 h-4 mr-2" /> Shop form ({p.problems.questions} questions)
                            </Button>
                        )}
                        {run.files?.accountant && (
                            <Button variant="outline" className="w-full sm:w-auto" onClick={() => onDownload('accountant')}>
                                <Download className="w-4 h-4 mr-2" /> Accountant form
                            </Button>
                        )}
                        {run.files?.report && (
                            <Button variant="outline" className="w-full sm:w-auto" onClick={() => onDownload('report')}>
                                <Download className="w-4 h-4 mr-2" /> Full stock check
                            </Button>
                        )}
                    </div>
                    {run.status === 'checked' && p.problems.questions > 0 && (
                        <div className="space-y-1">
                            <Label htmlFor="marg-answers">Got the shop form back filled in? Upload it and the answers are used.</Label>
                            <Input id="marg-answers" type="file" accept=".xlsx" className="text-xs" disabled={sending}
                                onChange={(e) => { const f = e.target.files?.[0]; if (f) onAnswers(f); e.target.value = ''; }} />
                            {run.hasAnswers && <p className="text-xs text-emerald-700">The shop&apos;s answers are being used (they are remembered for the next import too).</p>}
                        </div>
                    )}
                </section>
            )}
            {run.status === 'checked' && (
                <div className="space-y-2">
                    <Button className="w-full" disabled={!canImport || sending} onClick={onImport}>
                        Import into {outletName}
                    </Button>
                    <p className="text-xs text-muted-foreground">
                        Importing replaces this outlet&apos;s stock, customers, suppliers, ledgers and bills with the Marg data above.
                    </p>
                </div>
            )}
        </div>
    );
}

function PreviewPanel({ preview, done }: { preview: Preview; done: boolean }) {
    const pr = preview.problems;
    const issues = Object.entries(pr.issues);
    const fixes = Object.values(pr.fixes);
    return (
        <div className="space-y-4">
            <p className="text-sm text-slate-600">
                Marg company <b>{preview.company}</b> · stock as on <b>{formatDay(preview.stockDate)}</b> · bills from {formatDay(preview.period.from)}
            </p>

            <section className="rounded-lg border overflow-hidden">
                <div className="overflow-x-auto">
                    <table className="w-full text-xs sm:text-sm">
                        <thead className="bg-muted/50 text-xs text-muted-foreground">
                            <tr>
                                <th className="text-left font-medium px-2 sm:px-3 py-2">What</th>
                                <th className="text-right font-medium px-2 sm:px-3 py-2 whitespace-nowrap">{done ? 'Before' : 'MediFlow now'}</th>
                                <th className="text-right font-medium px-2 sm:px-3 py-2 whitespace-nowrap">After import</th>
                            </tr>
                        </thead>
                        {COMPARE.map((g) => (
                            <tbody key={g.title} className="border-t">
                                <tr><td colSpan={3} className="px-3 pt-3 pb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">{g.title}</td></tr>
                                {g.rows.map((row) => {
                                    const a = preview.now[row.key];
                                    const b = preview.marg[row.key];
                                    return (
                                        <tr key={row.key}>
                                            <td className="px-2 sm:px-3 py-1.5">{row.label}</td>
                                            <td className="px-1 sm:px-3 py-1.5 text-right tabular-nums text-muted-foreground whitespace-nowrap">{formatValue(a, row.money)}</td>
                                            <td className={cn('px-2 sm:px-3 py-1.5 text-right tabular-nums whitespace-nowrap', a !== b && 'font-semibold')}>{formatValue(b, row.money)}</td>
                                        </tr>
                                    );
                                })}
                            </tbody>
                        ))}
                    </table>
                </div>
            </section>

            {(issues.length > 0 || fixes.length > 0 || pr.batchesWithoutSupplier > 0) && (
                <section className="rounded-lg border p-4 space-y-3">
                    <h3 className="text-sm font-semibold text-muted-foreground uppercase tracking-wide">Things to know</h3>
                    {issues.map(([kind, g]) => (
                        <details key={kind} className="rounded-md border">
                            <summary className="flex items-center gap-2 cursor-pointer px-3 py-2 text-sm list-none">
                                {g.blocksBilling ? <AlertTriangle className="w-4 h-4 text-amber-600 shrink-0" /> : <ChevronDown className="w-4 h-4 text-muted-foreground shrink-0" />}
                                <span className="flex-1 min-w-0">{g.label}{g.blocksBilling && <span className="text-amber-700"> (cannot be billed until fixed)</span>}</span>
                                <span className="font-semibold tabular-nums">{g.count}</span>
                            </summary>
                            <ul className="max-h-64 overflow-y-auto border-t divide-y text-xs">
                                {g.rows.map((r, i) => (
                                    <li key={i} className="px-3 py-1.5">
                                        <span className="font-medium">{r.product}</span>{r.batch && <span className="text-muted-foreground"> · {r.batch}</span>}
                                        <span className="block text-muted-foreground">{r.detail}</span>
                                    </li>
                                ))}
                                {g.count > g.rows.length && <li className="px-3 py-1.5 text-muted-foreground">…and {g.count - g.rows.length} more (see the full stock check).</li>}
                            </ul>
                        </details>
                    ))}
                    {fixes.map((f) => (
                        <p key={f.label} className="text-sm flex justify-between gap-3">
                            <span>{f.label}</span>
                            <span className="tabular-nums whitespace-nowrap">{f.count}{f.amount ? ` · ${formatValue(f.amount, true)}` : ''}</span>
                        </p>
                    ))}
                    {pr.batchesWithoutSupplier > 0 && (
                        <p className="text-sm">{pr.batchesWithoutSupplier} batches have no supplier in Marg (they are loaded without one).</p>
                    )}
                </section>
            )}
        </div>
    );
}

function ConfirmImport({ open, onClose, outletName, preview, onConfirm }: {
    open: boolean; onClose: () => void; outletName: string; preview: Preview;
    onConfirm: (p: { confirm: string; password: string; acceptOpenIssues: boolean }) => Promise<void>;
}) {
    const [name, setName] = useState('');
    const [password, setPassword] = useState('');
    const [accept, setAccept] = useState(false);
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const blocking = blockingIssueCount(preview.problems);

    useEffect(() => { if (open) { setName(''); setPassword(''); setAccept(false); setError(''); } }, [open]);

    const ready = name === outletName && password.length > 0 && (blocking === 0 || accept) && !busy;

    async function submit() {
        setBusy(true);
        setError('');
        try {
            await onConfirm({ confirm: name, password, acceptOpenIssues: accept });
        } catch (e) {
            setError(apiErrorMessage(e, 'The import could not start.'));
        } finally {
            setBusy(false);
        }
    }

    return (
        <ModalShell open={open} onClose={onClose} title={`Import into ${outletName}`} size="sm"
            footer={<>
                <Button className="flex-1" disabled={!ready} onClick={submit}>
                    {busy && <Loader2 className="w-4 h-4 mr-2 animate-spin" />} Import now
                </Button>
                <Button variant="outline" onClick={onClose}>Cancel</Button>
            </>}>
            <ModalSection title="What happens">
                <p className="text-sm text-slate-600">
                    This outlet&apos;s stock, customers, suppliers, ledgers and bills are replaced with the Marg data you reviewed.
                    Other outlets are not touched. If anything goes wrong, nothing is changed.
                </p>
            </ModalSection>
            {blocking > 0 && (
                <ModalSection title="Open items">
                    <label className="flex gap-2 text-sm items-start">
                        <input type="checkbox" className="mt-1" checked={accept} onChange={(e) => setAccept(e.target.checked)} />
                        <span>{blocking} item(s) have no MRP or cost above MRP and cannot be billed until fixed. Import anyway.</span>
                    </label>
                </ModalSection>
            )}
            <ModalSection title="Confirm">
                <div className="space-y-3">
                    <div className="space-y-1">
                        <Label htmlFor="marg-confirm-name">Type the outlet name: <b>{outletName}</b></Label>
                        <Input id="marg-confirm-name" value={name} autoComplete="off" onChange={(e) => setName(e.target.value)} />
                    </div>
                    <div className="space-y-1">
                        <Label htmlFor="marg-confirm-password">Your password</Label>
                        <Input id="marg-confirm-password" type="password" value={password} autoComplete="current-password"
                            onChange={(e) => setPassword(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && ready) submit(); }} />
                    </div>
                    {error && <p className="text-sm text-red-700" role="alert">{error}</p>}
                </div>
            </ModalSection>
        </ModalShell>
    );
}

function History({ runs }: { runs: ImportRun[] }) {
    if (!runs.length) return null;
    return (
        <section className="rounded-lg border p-4 space-y-2">
            <h3 className="text-sm font-semibold text-muted-foreground uppercase tracking-wide">Earlier checks and imports</h3>
            <ul className="divide-y text-sm">
                {runs.map((r) => (
                    <li key={r.id} className="py-2 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-1">
                        <span className="min-w-0 truncate">{formatDay(r.createdAt)} · {r.company || 'Marg files'}{r.stockDate ? ` · stock ${formatDay(r.stockDate)}` : ''}</span>
                        <span className={cn('text-xs font-medium', r.status === 'done' ? 'text-emerald-700' : r.status === 'failed' ? 'text-red-700' : 'text-muted-foreground')}>
                            {r.status === 'done' ? `Imported by ${r.appliedBy || '-'}` : r.statusLabel}
                        </span>
                    </li>
                ))}
            </ul>
        </section>
    );
}
