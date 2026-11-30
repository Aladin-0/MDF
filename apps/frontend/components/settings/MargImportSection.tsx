'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { AlertTriangle, CheckCircle2, Download, FileUp, Loader2, Lock, Save, Upload, XCircle } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { ModalShell, ModalSection } from '@/components/shared/ModalShell';
import { useOutletId } from '@/hooks/useOutletId';
import { useToast } from '@/hooks/use-toast';
import { apiErrorMessage } from '@/lib/apiError';
import { cn } from '@/lib/utils';
import {
    COMPARE, FILE_HELP, applyImport, blockingIssueCount, choicesChanged, downloadImportFile, fetchImportRun, fetchImportState,
    formatDay, formatValue, isRunning, resumableRun, saveChoices, uploadAnswers, uploadMargFiles, uploadPlan,
    type ChoiceField, type DownloadKind, type Edit, type FileKind, type ImportRun, type ImportState, type Preview, type RowPick, type Use,
} from '@/lib/margImport';
import { CorrectionsList, DifferencesPanel, IssueList } from './MargImportReview';
import { MargBooksUpdate } from './MargBooksUpdate';
import { MargMasterUpdate } from './MargMasterUpdate';
import { MargStockUpdate } from './MargStockUpdate';
import { SettingsSectionHeader } from './SettingsSectionHeader';

/** What the user has chosen / corrected on the screen since the last check. */
interface Review {
    use: Partial<Record<ChoiceField, Use>>; fillBlanks: boolean; edits: Edit[]; picks: Record<string, Record<string, RowPick>>;
}
const reviewOf = (run: ImportRun | null): Review => ({
    use: { ...(run?.choices?.use ?? {}) }, fillBlanks: !!run?.choices?.fillBlanks, edits: [...(run?.choices?.edits ?? [])], picks: {},
});

const POLL_MS = 2000;
const KINDS: FileKind[] = ['master', 'daybook', 'stock'];

/**
 * Settings -> Import from Marg (super admin only). Upload Marg's files (all three, or only some), review what would be
 * loaded next to what MediFlow has now, correct values and choose what to keep where MediFlow and Marg differ, then
 * import. Nothing is saved until "Import" is confirmed with the outlet's name and password.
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
    const [review, setReview] = useState<Review>(reviewOf(null));
    // what the user came to do: add Marg's stock to what the outlet has, or replace the outlet's data (a new outlet)
    const [task, setTask] = useState<Task | null>(null);

    // a new check (or another run) starts from what was saved with it
    const reviewSource = `${run?.id}|${run?.checkedAt}|${run?.status}`;
    useEffect(() => { setReview(reviewOf(run)); }, [reviewSource]);   // eslint-disable-line react-hooks/exhaustive-deps
    const dirty = run?.status === 'checked' && choicesChanged(run.choices, review.use, review.fillBlanks, review.edits, review.picks);

    const loadState = useCallback(async () => {
        if (!outletId) return;
        try {
            const s = await fetchImportState(outletId);
            // pick up a check that is still running or waiting to be imported (e.g. after a page reload)
            const open = resumableRun(s);
            // open on what is in progress; else a locked outlet (already working in MediFlow) can only be updated
            const modeOf = (r: ImportRun): Task => (r.mode === 'update_stock' ? 'update' : r.mode === 'update_master' ? 'master' : r.mode === 'update_books' ? 'books' : 'replace');
            const inProgress = open && (isRunning(open.status) || open.status === 'checked');
            setTask((t) => t ?? (inProgress ? modeOf(open) : s.locked ? 'update' : open ? modeOf(open) : 'replace'));
            if (open) setRun(await fetchImportRun(outletId, open.id));
            setState(s);
        } catch (e) {
            setError(apiErrorMessage(e, 'Could not load the import screen.'));
        }
    }, [outletId]);

    useEffect(() => { setRun(null); setState(null); setTask(null); loadState(); }, [loadState]);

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
                    if (r.status === 'done') {
                        toast(r.mode === 'update_stock' || r.mode === 'update_master' || r.mode === 'update_books' ? { title: 'Updated', description: 'Only the changes you chose were made.' }
                            : { title: 'Import finished', description: 'The Marg data is now in MediFlow.' });
                    }
                    return;
                }
            } catch { /* a missed poll is retried */ }
            if (!stop) timer.current = setTimeout(tick, POLL_MS);
        };
        timer.current = setTimeout(tick, POLL_MS);
        return () => { stop = true; clearTimeout(timer.current); };
    }, [running, runId, outletId, loadState, toast]);

    const plan = uploadPlan(KINDS.filter((k) => chosen[k]), state?.kept);

    async function check() {
        if (!plan.ok) return;
        setSending(true);
        setError('');
        try {
            const r = await uploadMargFiles(outletId, chosen);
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

    async function saveReview() {
        if (!run) return;
        setSending(true);
        setError('');
        try {
            setRun(await saveChoices(outletId, run.id, review));
            toast({ title: 'Saved', description: 'The files are checked again with your choices.' });
        } catch (e) {
            setError(apiErrorMessage(e, 'Your choices could not be saved.'));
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

    const updateRun = run?.mode === 'update_stock' ? run : null;
    const masterRun = run?.mode === 'update_master' ? run : null;
    const booksRun = run?.mode === 'update_books' ? run : null;
    const replaceRun = run && !['update_stock', 'update_master', 'update_books'].includes(run.mode ?? '') ? run : null;
    const locked = state?.locked || replaceRun?.preview?.locked || '';
    const showPicker = !locked && (!replaceRun || replaceRun.status === 'done' || replaceRun.status === 'failed' || replaceRun.status === 'checked');

    return (
        <div>
            <SettingsSectionHeader
                icon={<FileUp />}
                title="Import from Marg"
                description="Bring your Marg data into MediFlow. You see everything before anything is saved."
            />

            {!state && !error && <p className="text-sm text-muted-foreground flex items-center gap-2"><Loader2 className="w-4 h-4 animate-spin" /> Loading…</p>}

            {state && (
                <div className="space-y-6">
                    {state.linkedCompany && (
                        <p className="text-sm text-slate-600">
                            {state.outlet.name} is linked to the Marg company <b>{state.linkedCompany}</b>. Only files of that company are accepted.
                        </p>
                    )}

                    <section className="space-y-2">
                        <h3 className="text-base font-semibold">What do you want to do?</h3>
                        <div className="grid gap-3 sm:grid-cols-2" role="radiogroup" aria-label="What do you want to do">
                            <TaskCard on={task === 'update'} onClick={() => setTask('update')} title="Update stock"
                                text="Bring Marg's stock report into this outlet. Nothing is deleted: you see every difference and choose what changes." />
                            <TaskCard on={task === 'master'} onClick={() => setTask('master')} title="Update customers & products"
                                text="Add the new customers, suppliers, ledgers and products from Marg's master file. Nothing is deleted; no balance changes." />
                            <TaskCard on={task === 'books'} onClick={() => setTask('books')} title="Update bills"
                                text="Add the bills, purchases and payments from Marg's daybook that MediFlow does not have. Bills that look the same are skipped unless you say add." />
                            <TaskCard on={task === 'replace'} onClick={() => setTask('replace')} title="Replace everything"
                                text={locked ? 'Not possible here: this outlet already has its own bills and data.' : 'For a new outlet: loads Marg\'s stock, customers, suppliers, ledgers and bills.'}
                                muted={!!locked} />
                        </div>
                    </section>

                    {error && (
                        <div className="flex gap-3 rounded-lg border border-red-300 bg-red-50 p-3 text-sm text-red-800" role="alert">
                            <XCircle className="w-4 h-4 mt-0.5 shrink-0" />
                            <p>{error}</p>
                        </div>
                    )}

                    {task === 'update' && (
                        <MargStockUpdate outletId={outletId} outletName={state.outlet.name} state={state} run={updateRun}
                            onRun={setRun} onDone={() => { loadState(); }} />
                    )}

                    {task === 'books' && (
                        <MargBooksUpdate outletId={outletId} outletName={state.outlet.name} state={state} run={booksRun}
                            onRun={setRun} onDone={() => { loadState(); }} />
                    )}

                    {task === 'master' && (
                        <MargMasterUpdate outletId={outletId} outletName={state.outlet.name} state={state} run={masterRun}
                            onRun={setRun} onDone={() => { loadState(); }} />
                    )}

                    {task === 'replace' && <>
                    {locked && (
                        <div className="flex gap-3 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                            <Lock className="w-4 h-4 mt-0.5 shrink-0" />
                            <p>{locked} To bring Marg&apos;s stock in without deleting anything, use <b>Update stock</b>.</p>
                        </div>
                    )}

                    {replaceRun && <RunPanel run={replaceRun} outletId={outletId} outletName={state.outlet.name} sending={sending}
                        onImport={() => setConfirmOpen(true)} onDownload={download} onAnswers={sendAnswers} canImport={!locked && !dirty}
                        review={review} onReview={setReview} />}
                    {dirty && (
                        <div className="sticky bottom-2 z-10 flex flex-col sm:flex-row sm:items-center gap-2 rounded-lg border border-amber-300 bg-amber-50 p-3 shadow-sm">
                            <p className="flex-1 text-sm text-amber-900">You changed choices or values. Save them and the files are checked again (about a minute). Import waits until then.</p>
                            <div className="flex gap-2">
                                <Button variant="outline" onClick={() => setReview(reviewOf(run))} disabled={sending}>Undo</Button>
                                <Button onClick={saveReview} disabled={sending}>
                                    {sending ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Save className="w-4 h-4 mr-2" />} Save and check again
                                </Button>
                            </div>
                        </div>
                    )}

                    {showPicker && (
                        <section className="rounded-lg border p-4 space-y-4">
                            <h3 className="text-sm font-semibold text-muted-foreground uppercase tracking-wide">
                                {run ? 'Check new files' : 'Step 1: choose the Marg files'}
                            </h3>
                            <p className="text-xs text-muted-foreground">
                                All three files load everything. The stock report (with the master file for Marg&apos;s pack sizes) replaces only the
                                stock. The daybook (with the master file, or the last import&apos;s) replaces customers, ledgers and bills.
                                {state.kept?.master && <> Kept from the last import: master file ({formatDay(state.kept.master.date)})
                                    {state.kept.stock && <>, stock report ({formatDay(state.kept.stock.date)})</>}.</>}
                            </p>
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
                            {KINDS.some((k) => chosen[k]) && (
                                <p className={cn('text-sm', plan.ok ? 'text-slate-700' : 'text-amber-800')}>{plan.words}</p>
                            )}
                            <Button className="w-full sm:w-auto" disabled={sending || state.busy || !plan.ok} onClick={check}>
                                {sending ? <Loader2 className="w-4 h-4 mr-2 animate-spin" /> : <Upload className="w-4 h-4 mr-2" />}
                                Check files
                            </Button>
                            <p className="text-xs text-muted-foreground">Checking changes nothing. It shows what would be loaded.</p>
                        </section>
                    )}

                    </>}

                    <History runs={state.runs} />
                </div>
            )}

            {replaceRun && replaceRun.preview && state && (
                <ConfirmImport open={confirmOpen} onClose={() => setConfirmOpen(false)} outletName={state.outlet.name}
                    preview={replaceRun.preview}
                    onConfirm={async (payload) => {
                        const r = await applyImport(outletId, replaceRun.id, payload);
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

type Task = 'update' | 'master' | 'books' | 'replace';

function TaskCard({ on, onClick, title, text, muted }: { on: boolean; onClick: () => void; title: string; text: string; muted?: boolean }) {
    return (
        <button type="button" role="radio" aria-checked={on} onClick={onClick}
            className={cn('rounded-lg border-2 p-4 text-left transition-colors', on ? 'border-primary bg-primary/5' : 'border-border hover:bg-muted',
                muted && !on && 'opacity-70')}>
            <span className="flex items-center gap-2 font-semibold">
                <span className={cn('w-4 h-4 rounded-full border-2 shrink-0', on ? 'border-primary bg-primary' : 'border-muted-foreground')} />
                {title}
            </span>
            <span className="block text-sm text-muted-foreground mt-1">{text}</span>
        </button>
    );
}

function RunPanel({ run, outletId, outletName, sending, canImport, onImport, onDownload, onAnswers, review, onReview }: {
    run: ImportRun; outletId: string; outletName: string; sending: boolean; canImport: boolean;
    onImport: () => void; onDownload: (k: DownloadKind) => void; onAnswers: (f: File) => void;
    review: Review; onReview: (r: Review) => void;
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
            {p && run.status === 'checked' && Object.keys(p.problems.issues).length > 0 && (
                <section className="rounded-lg border p-4 space-y-3">
                    <div>
                        <h3 className="text-sm font-semibold text-muted-foreground uppercase tracking-wide">To fix</h3>
                        <p className="text-xs text-muted-foreground mt-1">Type the right value in a row, or send the shop form and upload it back.</p>
                    </div>
                    {Object.entries(p.problems.issues).map(([kind, g]) => (
                        <IssueList key={kind} kind={kind} group={g} edits={review.edits} onEdits={(edits) => onReview({ ...review, edits })} />
                    ))}
                    <CorrectionsList edits={review.edits} onEdits={(edits) => onReview({ ...review, edits })} />
                </section>
            )}
            {p && run.status === 'checked' && p.mode !== 'books' && (
                <DifferencesPanel outletId={outletId} runId={run.id} groups={p.problems.differences ?? {}} filled={p.problems.filled ?? {}} fillForced={p.problems.fillForced} sizeChanges={p.problems.sizeChanges}
                    use={review.use} onUse={(f, u) => onReview({ ...review, use: { ...review.use, [f]: u } })}
                    fillBlanks={review.fillBlanks} onFillBlanks={(v) => onReview({ ...review, fillBlanks: v })}
                    picks={review.picks}
                    onPick={(f, key, pk) => onReview({ ...review, picks: { ...review.picks, [f]: { ...(review.picks[f] ?? {}), [key]: pk } } })} />
            )}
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
                        {canImport ? <>Importing replaces this outlet&apos;s data with the Marg data above ({(run.modeWords || '').toLowerCase()}).</>
                            : 'Save your changes first (the bar below), then import.'}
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
                Marg company <b>{preview.company}</b>{preview.stockDate && <> · stock as on <b>{formatDay(preview.stockDate)}</b></>} · bills from {formatDay(preview.period.from)}
            </p>
            {preview.modeWords && (
                <p className="text-sm rounded-md bg-muted/50 px-3 py-2">
                    <b>What is loaded:</b> {preview.modeWords}.
                    {preview.reused && Object.keys(preview.reused).length > 0 && (
                        <> Taken from the last import: {Object.entries(preview.reused).map(([k, d]) => `${k === 'stock' ? 'stock report' : `${k} file`} (${formatDay(d)})`).join(', ')}.</>
                    )}
                </p>
            )}
            {pr.shorterBooks && (
                <div className="flex gap-3 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900">
                    <AlertTriangle className="w-4 h-4 mt-0.5 shrink-0" />
                    <p>
                        This daybook has <b>{pr.shorterBooks.margBills}</b> sale bills from {formatDay(pr.shorterBooks.margFrom)}; MediFlow holds <b>{pr.shorterBooks.nowBills}</b> from {formatDay(pr.shorterBooks.nowFrom)}.
                        Importing replaces them, so bills missing from this daybook will be gone. Export the daybook from 1 April if that is not what you want.
                    </p>
                </div>
            )}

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

            {((done && issues.length > 0) || fixes.length > 0 || pr.batchesWithoutSupplier > 0 || pr.notes.length > 0) && (
                <section className="rounded-lg border p-4 space-y-3">
                    <h3 className="text-sm font-semibold text-muted-foreground uppercase tracking-wide">Things to know</h3>
                    {done && issues.map(([kind, g]) => (
                        <p key={kind} className="text-sm flex justify-between gap-3">
                            <span>{g.label}{g.blocksBilling && <span className="text-amber-700"> (cannot be billed until fixed)</span>}</span>
                            <span className="tabular-nums">{g.count}</span>
                        </p>
                    ))}
                    {fixes.map((f) => (
                        <p key={f.label} className="text-sm flex justify-between gap-3">
                            <span>{f.label}</span>
                            <span className="tabular-nums whitespace-nowrap">{f.count}{f.amount ? ` · ${formatValue(f.amount, true)}` : ''}</span>
                        </p>
                    ))}
                    {pr.notes.length > 0 && (
                        <ul className="list-disc pl-5 text-sm space-y-1 text-slate-700">
                            {pr.notes.slice(0, 8).map((n, i) => <li key={i}>{n}</li>)}
                            {pr.notes.length > 8 && <li className="text-muted-foreground">…and {pr.notes.length - 8} more in the full stock check.</li>}
                        </ul>
                    )}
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
    onConfirm: (p: { confirm: string; password: string; acceptOpenIssues: boolean; acceptShorterBooks: boolean }) => Promise<void>;
}) {
    const [name, setName] = useState('');
    const [password, setPassword] = useState('');
    const [accept, setAccept] = useState(false);
    const [acceptShorter, setAcceptShorter] = useState(false);
    const shorter = preview.problems.shorterBooks;
    const [busy, setBusy] = useState(false);
    const [error, setError] = useState('');
    const blocking = blockingIssueCount(preview.problems);

    useEffect(() => { if (open) { setName(''); setPassword(''); setAccept(false); setAcceptShorter(false); setError(''); } }, [open]);

    const ready = name === outletName && password.length > 0 && (blocking === 0 || accept) && (!shorter || acceptShorter) && !busy;

    async function submit() {
        setBusy(true);
        setError('');
        try {
            await onConfirm({ confirm: name, password, acceptOpenIssues: accept, acceptShorterBooks: acceptShorter });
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
                    {preview.modeWords ? `${preview.modeWords}: replaced with the Marg data you reviewed.` : 'This outlet\'s data is replaced with the Marg data you reviewed.'}
                    {' '}Other outlets are not touched. If anything goes wrong, nothing is changed.
                </p>
            </ModalSection>
            {shorter && (
                <ModalSection title="Fewer bills">
                    <label className="flex gap-2 text-sm items-start">
                        <input type="checkbox" className="mt-1" checked={acceptShorter} onChange={(e) => setAcceptShorter(e.target.checked)} />
                        <span>Replace MediFlow&apos;s {shorter.nowBills} sale bills with the daybook&apos;s {shorter.margBills}.</span>
                    </label>
                </ModalSection>
            )}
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
