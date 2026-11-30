"""
Settings -> Import from Marg (super admin only). Upload Marg's files, check them (a full trial load that is rolled back:
the preview), choose what to keep where MediFlow and Marg differ, correct values on the screen or with the shop's
filled-in form, then import. The work is done by the background job (apps/inventory/tasks.py -> marg_import/run.py);
these views only take the files, start the job and report on it.

  GET  /inventory/marg-import/?outletId=            lock state, linked Marg company, files kept from earlier imports, runs
  POST /inventory/marg-import/?outletId=            files master, daybook, stock (each optional, see `_mode`) -> a check
  GET  /inventory/marg-import/<id>/                 one run: status, progress, the preview, the choices
  GET  /inventory/marg-import/<id>/differences/     ?field=&q=&page=  the differences of one field, 50 a page
  POST /inventory/marg-import/<id>/choices/         {use, fillBlanks, picks, edits} -> checks again with them
  POST /inventory/marg-import/<id>/answers/         file: the shop's filled-in form -> checks again with the answers
  POST /inventory/marg-import/<id>/apply/           {confirm: <outlet name>, password, acceptOpenIssues, acceptShorterBooks}
  GET  /inventory/marg-import/<id>/files/<kind>/    kind = shop | accountant | report (Excel)

Which files may come alone:
  stock (+ master)          -> only the stock is replaced (the master's items: this upload's, else the last import's)
  daybook (+ master)        -> customers, suppliers, ledgers and bills; the stock stays. Needs a master: this upload's or the
                               last import's; and needs stock loaded from Marg before (the bills' items must exist)
  all three / daybook+stock -> everything
  master alone              -> refused: it changes nothing by itself
"""
import logging
from datetime import date, timedelta
from decimal import Decimal

from django.core.cache import cache
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.models import Outlet
from apps.core.permissions import CanImportMargData, user_can_access_outlet
from apps.core.ratelimit import FailureLimiter
from apps.inventory import expiry as ex
from apps.inventory.marg_import import files
from apps.inventory.marg_import import plan as P
from apps.inventory.marg_import import rules
from apps.inventory.marg_import import run as R
from apps.inventory.models import MargImportRun

log = logging.getLogger(__name__)
PASSWORD_LIMITER = FailureLimiter('marg-import:password', limit=5, window=15 * 60)
CHECK_VALID_FOR = timedelta(hours=24)
BUSY = (MargImportRun.QUEUED, MargImportRun.CHECKING, MargImportRun.IMPORTING)
LIGHT = ('id', 'outlet_id', 'created_by__name', 'created_at', 'status', 'status_at', 'mode', 'error', 'company', 'stock_date', 'checked_at', 'applied_at', 'applied_by__name')


def _bad(message, code='BAD_REQUEST', http=status.HTTP_400_BAD_REQUEST):
    # never a 401: the app signs the person out on every 401
    return Response({'error': {'code': code, 'message': message}}, status=http)


def _outlet(request):
    body = getattr(request, 'data', None)
    oid = request.query_params.get('outletId') or (body.get('outletId') if hasattr(body, 'get') else None)
    outlet = Outlet.objects.filter(id=oid).first() if oid else None
    if outlet is None or not user_can_access_outlet(request.user, outlet.id):
        return None
    return outlet


def _run_for(request, run_id):
    run = MargImportRun.objects.select_related('outlet', 'created_by', 'applied_by').defer('master_gz', 'daybook_gz', 'stock_gz', 'differences').filter(id=run_id).first()
    if run is None or not user_can_access_outlet(request.user, run.outlet_id):
        return None
    return run


def _start(run, apply, user):
    from apps.inventory.tasks import marg_import_task
    R.say(run.id, 'Waiting to start')
    try:
        marg_import_task.delay(str(run.id), apply, user.id)
    except Exception:            # the job queue is down: say so now instead of leaving the outlet "busy" for half an hour
        log.exception('marg import %s could not be queued', run.id)
        MargImportRun.objects.filter(id=run.id, status=MargImportRun.QUEUED).update(
            status=MargImportRun.FAILED, status_at=timezone.now(),
            error='The background worker could not be reached. Nothing was changed. Please try again in a minute.')


def _queue(run, apply, user, from_statuses, **save) -> bool:
    """
    Move the run to QUEUED and start it, only if it is still in one of `from_statuses` (a double click starts it once).
    `save` (new answers / choices) is written in the same update: they never land on a run that is being imported.
    """
    moved = MargImportRun.objects.filter(id=run.id, status__in=from_statuses).update(
        status=MargImportRun.QUEUED, status_at=timezone.now(), error='', **save)
    if moved:
        _start(run, apply, user)
    return bool(moved)


def _busy(outlet) -> bool:
    R.expire_stale(outlet)
    if cache.get(R.busy_key(outlet.id)):
        return True
    return MargImportRun.objects.filter(outlet=outlet, status__in=BUSY).exists()


def run_json(run, detail=False) -> dict:
    out = {
        'id': str(run.id), 'status': run.status, 'statusLabel': run.get_status_display(), 'error': run.error,
        'company': run.company, 'stockDate': run.stock_date.isoformat() if run.stock_date else None,
        'createdAt': run.created_at.isoformat(), 'createdBy': run.created_by.name if run.created_by_id else '',
        'checkedAt': run.checked_at.isoformat() if run.checked_at else None,
        'appliedAt': run.applied_at.isoformat() if run.applied_at else None, 'appliedBy': run.applied_by.name if run.applied_by_id else '',
    }
    out.update(mode=run.mode, modeWords=R.MODE_WORDS.get(run.mode, ''))
    if detail:
        ch = run.choices or {}
        out.update(progress=R.progress_of(run.id), preview=run.preview or None, hasAnswers=bool(run.answers_gz), reused=run.reused or {},
                   choices={'use': ch.get('use') or {}, 'fillBlanks': bool(ch.get('fillBlanks')), 'edits': ch.get('edits') or [],
                            'bulk': ch.get('bulk') or 'keep', 'bulkNew': ch.get('bulkNew') or {}, 'bulkDiffer': ch.get('bulkDiffer') or 'keep', 'bulkLike': ch.get('bulkLike') or 'skip', 'since': ch.get('since'),
                            'picks': sum(len(v) for v in (ch.get('picks') or {}).values())},
                   files={'shop': bool(run.shop_form), 'accountant': bool(run.accountant_form), 'report': bool(run.report_xlsx)})
    return out


def _kept(outlet, updates_too=False) -> dict:
    """
    The newest imported copy of each file kind: what a partial upload can lean on. kind -> {'id', 'date'}. Only imports
    that replaced the outlet's data count (a stock update brings no books), unless `updates_too` (a stock update itself).
    """
    out = {}
    modes = (*R.REPLACING, *R.UPDATES) if updates_too else R.REPLACING
    for kind in ('master', 'stock'):
        r = (MargImportRun.objects.filter(outlet=outlet, status=MargImportRun.DONE, mode__in=modes, **{f'{kind}_gz__isnull': False})
             .order_by('-applied_at').values('id', 'applied_at', 'reused').first())
        if r:       # a run that borrowed the file carries the date of the import that brought it
            out[kind] = {'id': str(r['id']), 'date': (r['reused'] or {}).get(kind) or r['applied_at'].date().isoformat()}
    return out


def _mode(given: set, kept: dict):
    """(mode, files to take from the last import) for the files chosen, or raise MargFileError in plain words."""
    if not given:
        raise files.MargFileError('Please choose at least one file.')
    if 'daybook' not in given:
        if 'stock' not in given:
            raise files.MargFileError('The master file alone changes nothing: choose the stock report with it (stock only), '
                                      'or the daybook (customers, ledgers and bills).')
        # stock only; the master (this upload's, else the last import's) gives pack sizes, HSN / GST and the 1 April
        # opening stock. Its ledgers are not loaded: they go with the bills that use them.
        return R.STOCK, ([] if 'master' in given else (['master'] if 'master' in kept else []))
    reuse = []
    if 'master' not in given:
        if 'master' not in kept:
            raise files.MargFileError('The daybook needs Marg\'s ledgers: please choose the master file too '
                                      '(this outlet has no earlier import to take them from).')
        reuse.append('master')
    if 'stock' in given:
        return R.FULL, reuse
    if 'stock' not in kept:
        raise files.MargFileError('MediFlow has no stock from Marg for this outlet yet, so the bills\' items are missing. '
                                  'Please choose the stock report too (or all three files).')
    return R.BOOKS, reuse + ['stock']       # the stock report of the last import only tells the batches' suppliers


GST_RATES = {Decimal(x) for x in ('0', '0.1', '0.25', '1', '1.5', '3', '5', '6', '7.5', '12', '18', '28')}


def _num(v, what, whole=False, low=Decimal('0'), high=Decimal('1000000')):
    try:
        d = Decimal(str(v))
    except Exception:
        raise ValueError(f'{what} must be a number.')
    if not d.is_finite() or d < low or d > high or (whole and d != d.to_integral_value()):
        raise ValueError(f'{what} must be {"a whole number " if whole else ""}between {low} and {high}.')
    return int(d) if whole else float(d)


def clean_edits(raw) -> list:
    """The corrections typed on the screen, checked. Raises ValueError with words for the user."""
    if not isinstance(raw, list) or len(raw) > 5000:
        raise ValueError('Too many corrections at once.')
    out = []
    for e in raw:
        if not isinstance(e, dict) or not str(e.get('product') or '').strip():
            raise ValueError('A correction is missing its product.')
        c = {'product': str(e['product'])[:255], 'batch': str(e.get('batch') or '')[:100], 'kind': str(e.get('kind') or '')[:30]}
        name = c['product'] + (f' ({c["batch"]})' if c['batch'] else '')
        if e.get('mrp') not in (None, ''):
            c['mrp'] = _num(e['mrp'], f'MRP of {name}', low=Decimal('0.01'))
        if e.get('cost') not in (None, ''):
            c['cost'] = _num(e['cost'], f'Cost of {name}', low=Decimal('0.01'))
        if e.get('loose') not in (None, ''):
            c['loose'] = _num(e['loose'], f'Loose pieces of {name}', whole=True, high=Decimal('10000'))
        if e.get('stock') not in (None, ''):
            c['stock'] = _num(e['stock'], f'Packs counted of {name}', whole=True)
        if e.get('hsn') not in (None, ''):
            if not rules.valid_hsn(str(e['hsn'])):
                raise ValueError(f'HSN of {name} must be 4, 6 or 8 digits.')
            c['hsn'] = str(e['hsn']).strip()
        if e.get('gst') not in (None, ''):
            g = Decimal(str(_num(e['gst'], f'GST of {name}', high=Decimal('28'))))
            if g not in GST_RATES:
                raise ValueError(f'GST of {name} must be one of 0, 0.25, 3, 5, 12, 18 or 28.')
            c['gst'] = float(g)
        if len(c) > 3:
            out.append(c)
    return out


def clean_choices(data, stored: dict) -> dict:
    """The stored choices with this request's changes on top. `picks` holds only changed rows ({'use': null} removes one)."""
    use = data.get('use') if isinstance(data.get('use'), dict) else (stored.get('use') or {})
    use = {k: v for k, v in use.items() if k in P.CHOICE_FIELDS and v in (P.MEDIFLOW, P.MARG, P.EACH)}
    picks = {k: dict(v) for k, v in (stored.get('picks') or {}).items() if k in P.CHOICE_FIELDS}
    for fld, rows in (data.get('picks') or {}).items():
        if fld not in P.CHOICE_FIELDS or not isinstance(rows, dict):
            continue
        mine = picks.setdefault(fld, {})
        for key, p in rows.items():
            if not isinstance(p, dict) or p.get('use') not in (P.MEDIFLOW, P.MARG):
                mine.pop(str(key), None)
            else:
                mine[str(key)[:300]] = {'use': p['use'], 'mediflow': str(p.get('mediflow') or '')[:300], 'marg': str(p.get('marg') or '')[:300]}
    if sum(len(v) for v in picks.values()) > 20000:
        raise ValueError('Too many single choices. Choose a whole column instead.')
    edits = clean_edits(data['edits']) if 'edits' in data else (stored.get('edits') or [])
    fill = bool(data['fillBlanks']) if 'fillBlanks' in data else bool(stored.get('fillBlanks'))
    out = {'use': use, 'fillBlanks': fill, 'picks': picks, 'edits': edits}
    for k in ('qtyFor', 'formQty'):          # which stock report the quantity answers belong to (run.carry_choices)
        if k in stored:
            out[k] = stored[k]
    return out


class MargImportView(APIView):
    permission_classes = [CanImportMargData]

    def get(self, request):
        outlet = _outlet(request)
        if outlet is None:
            return _bad('Outlet not found', 'OUTLET_NOT_FOUND', status.HTTP_404_NOT_FOUND)
        R.expire_stale(outlet)
        runs = MargImportRun.objects.filter(outlet=outlet).select_related('created_by', 'applied_by').only(*LIGHT)[:20]
        last = R.last_import(outlet)
        linked = outlet.marg_imports.filter(status=MargImportRun.DONE).exclude(company='').order_by('applied_at').values_list('company', flat=True).first()
        return Response({
            'outlet': {'id': str(outlet.id), 'name': outlet.name},
            'locked': R.lock_reason(outlet), 'linkedCompany': linked or '', 'busy': _busy(outlet), 'kept': _kept(outlet),
            'lastImport': run_json(last) if last else None, 'runs': [run_json(r) for r in runs],
        })

    def post(self, request):
        outlet = _outlet(request)
        if outlet is None:
            return _bad('Outlet not found', 'OUTLET_NOT_FOUND', status.HTTP_404_NOT_FOUND)
        if _busy(outlet):
            return _bad('An import of this outlet is already running. Please wait for it to finish.', 'BUSY', status.HTTP_409_CONFLICT)
        kind = request.query_params.get('kind') or request.data.get('kind') or ''
        update = kind in ('update', 'update_master', 'update_books')
        if not update:
            locked = R.lock_reason(outlet)
            if locked:          # even a check would delete and reload this outlet's books inside a transaction
                return _bad(locked, 'LOCKED', status.HTTP_409_CONFLICT)
        raw = {}
        for field, label in (('master', 'master'), ('daybook', 'daybook'), ('stock', 'stock report')):
            f = request.FILES.get(field)
            if f is None:
                continue
            try:
                raw[field] = files.unpack(f.read(), 'stock' if field == 'stock' else label)
            except files.MargFileError as e:
                return _bad(str(e), 'BAD_FILE')
            except Exception:
                return _bad(f'The {label} file could not be read. Please export it again from Marg.', 'BAD_FILE')
        kept = _kept(outlet, updates_too=update)
        if kind == 'update_books':      # bills, purchases, returns, money entries: the daybook only
            if 'daybook' not in raw:
                return _bad('Please choose the daybook file.', 'FILE_MISSING')
            if set(raw) - {'daybook'}:
                return _bad('This update takes only the daybook. Add new customers and products first with "Update customers & products".', 'FILE_MISSING')
            mode, reuse = R.UPDATE_BOOKS, []
        elif kind == 'update_master':     # customers / suppliers / ledgers / products: the master file only
            if 'master' not in raw:
                return _bad('Please choose the master file.', 'FILE_MISSING')
            if set(raw) - {'master'}:
                return _bad('This update takes only the master file (customers, suppliers, ledgers and products).', 'FILE_MISSING')
            mode, reuse = R.UPDATE_MASTER, []
        elif update:      # a stock update: the stock report, with the master for Marg's pack sizes (this one or the last)
            if 'stock' not in raw:
                return _bad('Please choose the stock report.', 'FILE_MISSING')
            if 'daybook' in raw:
                return _bad('A stock update takes the stock report (and the master file). The daybook is not used here.', 'FILE_MISSING')
            mode, reuse = R.UPDATE_STOCK, ([] if 'master' in raw or 'master' not in kept else ['master'])
        else:
            try:
                mode, reuse = _mode(set(raw), kept)
            except files.MargFileError as e:
                return _bad(str(e), 'FILE_MISSING')
        try:
            found = {}
            if 'master' in raw:
                text = raw['master'].decode('latin-1')
                R.check_master(text)
                found['master'] = files.company_of(text)
            if 'daybook' in raw:
                text = raw['daybook'].decode('latin-1')
                R.check_daybook(text)
                found['daybook'] = files.company_of(text)
            sheet = files.stock_from_bytes(raw['stock']) if 'stock' in raw else None
            if sheet is not None:
                found['stock'] = sheet.company
            company = R.company_check(outlet, found)
        except files.MargFileError as e:
            return _bad(str(e), 'BAD_FILE')
        blobs = {k: R.gz(v) for k, v in raw.items()}
        for kind in reuse:              # the file of the newest import that holds one
            blobs[kind] = bytes(MargImportRun.objects.filter(id=kept[kind]['id']).values_list(f'{kind}_gz', flat=True).first())
        older = MargImportRun.objects.filter(outlet=outlet).order_by('-created_at')
        answers = None if update else older.filter(answers_gz__isnull=False).values_list('answers_gz', flat=True).first()
        stock_bytes = raw.get('stock') or (R.ungz(blobs['stock']) if blobs.get('stock') else b'')
        if kind == 'update_master':       # "same one" answers of the earlier updates are remembered (only for those exact pairs)
            last = older.filter(mode=R.UPDATE_MASTER, status=MargImportRun.DONE).values_list('choices', flat=True).first()
            choices = {'known': (last or {}).get('known') or {}}
        else:       # a stock update starts from the defaults: its choices are about one day's numbers
            choices = ({} if update else
                       R.carry_choices(next((c for c in older.filter(mode__in=R.REPLACING).values_list('choices', flat=True)[:20] if c), {}),
                                       R.stock_sha(stock_bytes)))
        run = MargImportRun.objects.create(
            outlet=outlet, created_by=request.user, company=company, stock_date=sheet.as_on if sheet and mode != R.BOOKS else None,
            mode=mode, reused={k: kept[k]['date'] for k in reuse},
            files_sha256=R.hash_files(*(raw[k] for k in sorted(raw))),
            master_gz=blobs.get('master'), daybook_gz=blobs.get('daybook'), stock_gz=blobs.get('stock'),
            answers_gz=bytes(answers) if answers else None,     # the shop's answers from the last time are applied again
            choices=choices,                                    # and the choices made on this screen
        )
        _start(run, False, request.user)
        run.refresh_from_db()
        return Response(run_json(run, detail=True), status=status.HTTP_202_ACCEPTED)


class MargImportRunView(APIView):
    permission_classes = [CanImportMargData]

    def get(self, request, run_id):
        run = _run_for(request, run_id)
        if run is None:
            return _bad('Import not found', 'NOT_FOUND', status.HTTP_404_NOT_FOUND)
        if R.expire_stale(run.outlet):
            run = _run_for(request, run_id)
        return Response(run_json(run, detail=True))


class MargImportDifferencesView(APIView):
    """The differences one check found for one field, 50 a page (a full catalogue can differ in thousands of rows)."""
    permission_classes = [CanImportMargData]
    PAGE = 50

    def get(self, request, run_id):
        run = MargImportRun.objects.filter(id=run_id).only('id', 'outlet_id', 'differences', 'choices').first()
        if run is None or not user_can_access_outlet(request.user, run.outlet_id):
            return _bad('Import not found', 'NOT_FOUND', status.HTTP_404_NOT_FOUND)
        fld = request.query_params.get('field') or ''
        q = ' '.join((request.query_params.get('q') or '').upper().split())
        rows = [d for d in (run.differences or []) if d.get('field') == fld and (not q or q in (d.get('product') or '').upper())]
        try:
            page = max(int(request.query_params.get('page') or 1), 1)
        except ValueError:
            page = 1
        picks = ((run.choices or {}).get('picks') or {}).get(fld, {})
        chunk = rows[(page - 1) * self.PAGE: page * self.PAGE]
        for d in chunk:
            p = picks.get(d['key'])
            d['picked'] = p['use'] if p and p.get('mediflow') == d['mediflow'] and p.get('marg') == d['marg'] else None
        return Response({'field': fld, 'label': P.CHOICE_FIELDS.get(fld) or P.INFO_FIELDS.get(fld, ''), 'rows': chunk, 'total': len(rows), 'page': page,
                         'pages': max((len(rows) + self.PAGE - 1) // self.PAGE, 1)})


class MargImportChoicesView(APIView):
    """Save what to keep where MediFlow and Marg differ, and the corrections typed on the screen; then check again."""
    permission_classes = [CanImportMargData]

    def post(self, request, run_id):
        run = _run_for(request, run_id)
        if run is None:
            return _bad('Import not found', 'NOT_FOUND', status.HTTP_404_NOT_FOUND)
        if run.status not in (MargImportRun.CHECKED, MargImportRun.FAILED):
            return _bad('Wait for the check to finish first.', 'NOT_READY', status.HTTP_409_CONFLICT)
        if _busy(run.outlet):
            return _bad('An import of this outlet is already running. Please wait for it to finish.', 'BUSY', status.HTTP_409_CONFLICT)
        if not isinstance(request.data, dict):
            return _bad('Nothing to save.')
        try:
            choices = clean_choices(request.data, run.choices or {})
        except ValueError as e:
            return _bad(str(e), 'BAD_CHOICE')
        locked = R.lock_reason(run.outlet)
        if locked:
            return _bad(locked, 'LOCKED', status.HTTP_409_CONFLICT)
        if not _queue(run, False, request.user, (MargImportRun.CHECKED, MargImportRun.FAILED), choices=choices):
            return _bad('This import changed meanwhile. Please reload the page.', 'NOT_READY', status.HTTP_409_CONFLICT)
        run = _run_for(request, run_id)
        return Response(run_json(run, detail=True), status=status.HTTP_202_ACCEPTED)


def _update_run(request, run_id):
    run = MargImportRun.objects.filter(id=run_id).select_related('outlet').only(
        'id', 'outlet_id', 'outlet__name', 'status', 'mode', 'choices', 'differences', 'preview').first()
    if run is None or not user_can_access_outlet(request.user, run.outlet_id) or run.mode not in R.UPDATES:
        return None
    return run


def _module(run):
    from apps.inventory.marg_import import books_update, master_update, stock_update
    return {R.UPDATE_MASTER: master_update, R.UPDATE_BOOKS: books_update}.get(run.mode, stock_update)


def _master_rows(request, run):
    """The master update's rows: ?kind=needs|new|lookalike|differ|same|changes&type=customer|supplier|ledger|product"""
    MU = _module(run)
    kind = request.query_params.get('kind') or ''
    typ = request.query_params.get('type') or ''
    q = ' '.join((request.query_params.get('q') or '').upper().split())
    choices = run.choices or {}
    out = []
    for r in (run.differences or {}).get('rows') or []:
        c = MU.choice_of(r, choices)
        if kind == 'needs' and c is not None:
            continue
        if kind == 'changes' and not MU.is_change(r, c):
            continue
        if kind not in ('', 'needs', 'changes') and r['kind'] != kind:
            continue
        if typ and r['type'] != typ:
            continue
        hay = ' '.join(str(r.get(k) or '') for k in ('name', 'number', 'party', 'mediflowName')).upper()
        if q and q not in hay:
            continue
        out.append({**r, 'choice': c, 'picked': (choices.get('rows') or {}).get(r['key'])})
    return out


class MargStockRowsView(APIView):
    """The rows of a stock update, 50 a page: ?kind=different|new|lookalike|only_mediflow|same|changes&q=&page="""
    permission_classes = [CanImportMargData]
    PAGE = 50

    def get(self, request, run_id):
        from apps.inventory.marg_import import stock_update as SU
        run = _update_run(request, run_id)
        if run is None:
            return _bad('Import not found', 'NOT_FOUND', status.HTTP_404_NOT_FOUND)
        if run.mode in (R.UPDATE_MASTER, R.UPDATE_BOOKS):
            out = _master_rows(request, run)
            return self._page(request, out)
        kind = request.query_params.get('kind') or ''
        q = ' '.join((request.query_params.get('q') or '').upper().split())
        choices = run.choices or {}
        out = []
        for r in (run.differences or {}).get('rows') or []:
            c = SU.choice_of(r, choices)
            if kind == 'changes':           # what the update will do
                t = SU.target_units(r, c) if c else None
                adds = bool(c) and SU.adds_batch(r, c)
                before = 0 if adds else r.get('mediflowUnits') or 0
                if c is not None and (t is None or (t == before and not adds)):
                    continue
            elif kind == 'needs':           # rows the user must decide
                if c is not None:
                    continue
            elif kind and r['kind'] != kind:
                continue
            if q and q not in r['product'].upper() and q not in (r.get('batch') or '').upper():
                continue
            out.append({**r, 'choice': c, 'picked': (choices.get('rows') or {}).get(r['key'])})
        return self._page(request, out)

    def _page(self, request, out):
        try:
            page = max(int(request.query_params.get('page') or 1), 1)
        except ValueError:
            page = 1
        return Response({'rows': out[(page - 1) * self.PAGE: page * self.PAGE], 'total': len(out), 'page': page,
                         'pages': max((len(out) + self.PAGE - 1) // self.PAGE, 1)})


class MargStockChoicesView(APIView):
    """Save the choices of a stock update ({bulk?, rows: {key: choice | null}}) and answer the new totals. No re-check."""
    permission_classes = [CanImportMargData]

    def post(self, request, run_id):
        from apps.inventory.marg_import import stock_update as SU
        run = _update_run(request, run_id)
        if run is None:
            return _bad('Import not found', 'NOT_FOUND', status.HTTP_404_NOT_FOUND)
        if run.status != MargImportRun.CHECKED:
            return _bad('This stock update is not waiting for choices any more. Please reload the page.', 'NOT_READY', status.HTTP_409_CONFLICT)
        data = request.data if isinstance(request.data, dict) else {}
        stored = run.differences or {}
        by_key = {r['key']: r for r in stored.get('rows') or []}
        if run.mode == R.UPDATE_MASTER:
            return self._master(run, data, stored, by_key)
        if run.mode == R.UPDATE_BOOKS:
            return self._books(run, data, stored, by_key)
        choices = {'bulk': (run.choices or {}).get('bulk') or 'keep', 'rows': dict((run.choices or {}).get('rows') or {})}
        if 'bulk' in data:
            if data['bulk'] not in SU.BULK:
                return _bad('Unknown quick choice.', 'BAD_CHOICE')
            choices['bulk'] = data['bulk']
            if data.get('clearRows'):       # "for all": the quick button wins over earlier single picks of those rows
                kinds = {SU.DIFFERENT}
                choices['rows'] = {k: v for k, v in choices['rows'].items() if by_key.get(k, {}).get('kind') not in kinds}
        if 'bulkNeeds' in data:
            if data['bulkNeeds'] not in SU.BULK_NEEDS:
                return _bad('Unknown quick choice.', 'BAD_CHOICE')
            SU.apply_bulk_needs(stored.get('rows') or [], choices, data['bulkNeeds'])
        rows_in = data.get('rows') or {}
        if not isinstance(rows_in, dict) or len(rows_in) > 5000:
            return _bad('Too many changes at once.', 'BAD_CHOICE')
        try:
            for key, raw in rows_in.items():
                row = by_key.get(str(key))
                if row is None:
                    continue
                c = SU.clean_row_choice(row, raw)
                if c is None:
                    choices['rows'].pop(row['key'], None)
                else:
                    choices['rows'][row['key']] = c
        except ValueError as e:
            return _bad(str(e), 'BAD_CHOICE')
        moved = MargImportRun.objects.filter(id=run.id, status=MargImportRun.CHECKED).update(choices=choices)
        if not moved:
            return _bad('This stock update is not waiting for choices any more. Please reload the page.', 'NOT_READY', status.HTTP_409_CONFLICT)
        summary = SU.summary(stored.get('rows') or [], choices, stored.get('now') or {})
        MargImportRun.objects.filter(id=run.id).update(preview={**(run.preview or {}), 'stock': summary})
        return Response({'stock': summary, 'bulk': choices['bulk']})

    def _books(self, run, data, stored, by_key):
        """Choices of a bills update. The quick choice for look-alikes holds for this import only (never carried)."""
        from apps.inventory.marg_import import books_update as BU
        old = run.choices or {}
        choices = {'bulkNew': dict(old.get('bulkNew') or {}), 'bulkLike': old.get('bulkLike') or BU.SKIP, 'rows': dict(old.get('rows') or {}),
                   'since': old.get('since')}
        if 'since' in data:          # "MediFlow has its own bills from": a day, or null (add Marg's bills of every day)
            if data['since'] in (None, ''):
                choices['since'] = None
            else:
                try:
                    choices['since'] = date.fromisoformat(str(data['since'])).isoformat()
                except ValueError:
                    return _bad('That is not a date.', 'BAD_CHOICE')
        bulk_new = data.get('bulkNew')
        if bulk_new is not None:
            if not isinstance(bulk_new, dict) or any(t not in BU.TYPES or v not in (BU.ADD, BU.SKIP) for t, v in bulk_new.items()):
                return _bad('Unknown quick choice.', 'BAD_CHOICE')
            choices['bulkNew'].update(bulk_new)
            if data.get('clearRows'):
                choices['rows'] = {k: v for k, v in choices['rows'].items()
                                   if not (by_key.get(k, {}).get('kind') == BU.NEW and by_key[k]['type'] in bulk_new)}
        if 'bulkLike' in data:
            if data['bulkLike'] not in (BU.ADD, BU.SKIP):
                return _bad('Unknown quick choice.', 'BAD_CHOICE')
            choices['bulkLike'] = data['bulkLike']
            if data.get('clearRows'):
                choices['rows'] = {k: v for k, v in choices['rows'].items() if by_key.get(k, {}).get('kind') != BU.LOOKALIKE}
        rows_in = data.get('rows') or {}
        if not isinstance(rows_in, dict) or len(rows_in) > 5000:
            return _bad('Too many changes at once.', 'BAD_CHOICE')
        try:
            for key, raw in rows_in.items():
                row = by_key.get(str(key))
                if row is None:
                    continue
                c = BU.clean_row_choice(row, raw)
                if c is None:
                    choices['rows'].pop(row['key'], None)
                else:
                    choices['rows'][row['key']] = c
        except ValueError as e:
            return _bad(str(e), 'BAD_CHOICE')
        if not MargImportRun.objects.filter(id=run.id, status=MargImportRun.CHECKED).update(choices=choices):
            return _bad('This update is not waiting for choices any more. Please reload the page.', 'NOT_READY', status.HTTP_409_CONFLICT)
        summary = BU.summary(stored.get('rows') or [], choices)
        MargImportRun.objects.filter(id=run.id).update(preview={**(run.preview or {}), 'books': summary})
        return Response({'books': summary, 'bulkNew': choices['bulkNew'], 'bulkLike': choices['bulkLike'], 'since': choices['since']})

    def _master(self, run, data, stored, by_key):
        from apps.inventory.marg_import import master_update as MU
        old = run.choices or {}
        choices = {'bulkNew': dict(old.get('bulkNew') or {}), 'bulkDiffer': old.get('bulkDiffer') or MU.KEEP, 'rows': dict(old.get('rows') or {}),
                   'known': old.get('known') or {}}
        bulk_new = data.get('bulkNew')
        if bulk_new is not None:
            if not isinstance(bulk_new, dict) or any(t not in MU.TYPES or v not in MU.BULK_NEW for t, v in bulk_new.items()):
                return _bad('Unknown quick choice.', 'BAD_CHOICE')
            choices['bulkNew'].update(bulk_new)
            if data.get('clearRows'):
                choices['rows'] = {k: v for k, v in choices['rows'].items()
                                   if not (by_key.get(k, {}).get('kind') == MU.NEW and by_key[k]['type'] in bulk_new)}
        if 'bulkDiffer' in data:
            if data['bulkDiffer'] not in MU.BULK_DIFFER:
                return _bad('Unknown quick choice.', 'BAD_CHOICE')
            choices['bulkDiffer'] = data['bulkDiffer']
            if data.get('clearRows'):
                choices['rows'] = {k: v for k, v in choices['rows'].items() if by_key.get(k, {}).get('kind') != MU.DIFFER}
        rows_in = data.get('rows') or {}
        if not isinstance(rows_in, dict) or len(rows_in) > 5000:
            return _bad('Too many changes at once.', 'BAD_CHOICE')
        try:
            for key, raw in rows_in.items():
                row = by_key.get(str(key))
                if row is None:
                    continue
                c = MU.clean_row_choice(row, raw)
                if c is None:
                    choices['rows'].pop(row['key'], None)
                else:
                    choices['rows'][row['key']] = c
        except ValueError as e:
            return _bad(str(e), 'BAD_CHOICE')
        if not MargImportRun.objects.filter(id=run.id, status=MargImportRun.CHECKED).update(choices=choices):
            return _bad('This update is not waiting for choices any more. Please reload the page.', 'NOT_READY', status.HTTP_409_CONFLICT)
        summary = MU.summary(stored.get('rows') or [], choices)
        MargImportRun.objects.filter(id=run.id).update(preview={**(run.preview or {}), 'master': summary})
        return Response({'master': summary, 'bulkNew': choices['bulkNew'], 'bulkDiffer': choices['bulkDiffer']})


class MargImportAnswersView(APIView):
    permission_classes = [CanImportMargData]

    def post(self, request, run_id):
        run = _run_for(request, run_id)
        if run is None:
            return _bad('Import not found', 'NOT_FOUND', status.HTTP_404_NOT_FOUND)
        if run.status not in (MargImportRun.CHECKED, MargImportRun.FAILED):
            return _bad('Wait for the check to finish first.', 'NOT_READY', status.HTTP_409_CONFLICT)
        if _busy(run.outlet):
            return _bad('An import of this outlet is already running. Please wait for it to finish.', 'BUSY', status.HTTP_409_CONFLICT)
        f = request.FILES.get('file')
        if f is None:
            return _bad('Please choose the filled-in form.', 'FILE_MISSING')
        data = f.read()
        try:
            from apps.inventory.marg_import import report
            import io
            if data[:2] == b'\x1f\x8b':        # gzipped by the browser; an .xlsx itself is a zip and is read as it is
                data = files.unpack(data, 'form')
            answers = report.read_answers(io.BytesIO(data))
        except Exception:
            return _bad('This is not the form MediFlow gave you (please send back the same Excel file, filled in).', 'BAD_FILE')
        given = sum(len(getattr(answers, k)) for k in ('mrp', 'cost', 'loose', 'stock', 'pack_size', 'tax'))
        if not given:
            return _bad('The form has no answers in it yet (the yellow boxes are empty).', 'EMPTY_FORM')
        locked = R.lock_reason(run.outlet)
        if locked:
            return _bad(locked, 'LOCKED', status.HTTP_409_CONFLICT)
        choices = {**(run.choices or {}), 'formQty': True}       # its loose / count answers are for this stock report
        if not _queue(run, False, request.user, (MargImportRun.CHECKED, MargImportRun.FAILED), answers_gz=R.gz(data), choices=choices):
            return _bad('This import changed meanwhile. Please reload the page.', 'NOT_READY', status.HTTP_409_CONFLICT)
        run = _run_for(request, run_id)
        return Response(run_json(run, detail=True), status=status.HTTP_202_ACCEPTED)


class MargImportApplyView(APIView):
    permission_classes = [CanImportMargData]

    def post(self, request, run_id):
        run = _run_for(request, run_id)
        if run is None:
            return _bad('Import not found', 'NOT_FOUND', status.HTTP_404_NOT_FOUND)
        outlet = run.outlet
        if run.status != MargImportRun.CHECKED:
            return _bad('Check the files first; only a checked import can be imported.', 'NOT_CHECKED', status.HTTP_409_CONFLICT)
        if not run.checked_at or timezone.now() - run.checked_at > CHECK_VALID_FOR:
            return _bad('This check is more than a day old. Please check the files again.', 'CHECK_TOO_OLD', status.HTTP_409_CONFLICT)
        newer = MargImportRun.objects.filter(outlet=outlet, applied_at__isnull=False, applied_at__gt=run.created_at).exclude(id=run.id).exists()
        if newer:
            return _bad('Another import was done after this check. Please check the files again.', 'STALE_CHECK', status.HTTP_409_CONFLICT)
        if _busy(outlet):
            return _bad('An import of this outlet is already running. Please wait for it to finish.', 'BUSY', status.HTTP_409_CONFLICT)
        update = run.mode in R.UPDATES
        if not update:
            locked = R.lock_reason(outlet)
            if locked:
                return _bad(locked, 'LOCKED', status.HTTP_409_CONFLICT)
        else:
            st = (run.preview or {}).get('stock') or (run.preview or {}).get('master') or (run.preview or {}).get('books') or {}
            if st.get('needChoice'):
                return _bad(f'{st["needChoice"]} batch(es) still need your choice. Choose for them first.', 'NEEDS_CHOICE')
            if not st.get('changes'):
                return _bad('Nothing to change: you chose to keep everything as it is in MediFlow.', 'NOTHING_TO_DO')
        if (str(request.data.get('confirm') or '')).strip() != outlet.name:
            return _bad(f'Type the outlet\'s name exactly ("{outlet.name}") to confirm.', 'CONFIRM_NAME')
        problems = (run.preview or {}).get('problems', {}).get('issues', {})
        blocking = [v for v in problems.values() if v.get('blocksBilling')]
        if update and ((run.preview or {}).get('stock') or {}).get('addedWithoutMrp'):
            blocking = [True]
        if blocking and not request.data.get('acceptOpenIssues'):
            return _bad('Some items cannot be billed yet (missing MRP or cost above MRP). Tick the box to import anyway.', 'OPEN_ISSUES')
        shorter = (run.preview or {}).get('problems', {}).get('shorterBooks')
        if shorter and not request.data.get('acceptShorterBooks'):
            return _bad('The daybook has fewer bills than MediFlow holds now. Tick the box to replace them anyway.', 'SHORTER_BOOKS')
        password = str(request.data.get('password') or '')
        if not password:
            return _bad('Enter your password to confirm.', 'PASSWORD_REQUIRED')
        wait = PASSWORD_LIMITER.blocked_for(request.user.id)
        if wait:
            return _bad(f'Too many wrong passwords. Try again in {max(wait // 60, 1)} minute(s).', 'TOO_MANY_ATTEMPTS', status.HTTP_429_TOO_MANY_REQUESTS)
        if not ex.confirms_identity(request.user, password):
            PASSWORD_LIMITER.record_failure(request.user.id)
            return _bad('Wrong password', 'WRONG_PASSWORD')
        PASSWORD_LIMITER.reset(request.user.id)
        if not _queue(run, True, request.user, (MargImportRun.CHECKED,)):
            return _bad('This import has already been started.', 'NOT_CHECKED', status.HTTP_409_CONFLICT)
        run = _run_for(request, run_id)
        return Response(run_json(run, detail=True), status=status.HTTP_202_ACCEPTED)


class MargImportFileView(APIView):
    permission_classes = [CanImportMargData]
    NAMES = {'shop': ('shop_form', 'please-fill-shop'), 'accountant': ('accountant_form', 'please-check-accountant'), 'report': ('report_xlsx', 'import-check-lists')}

    def get(self, request, run_id, kind):
        if kind not in self.NAMES:
            return _bad('Unknown file', 'NOT_FOUND', status.HTTP_404_NOT_FOUND)
        run = _run_for(request, run_id)
        field, name = self.NAMES[kind]
        data = getattr(run, field, None) if run else None
        if not data:
            return _bad('File not found', 'NOT_FOUND', status.HTTP_404_NOT_FOUND)
        safe = ''.join(ch if ch.isalnum() else '-' for ch in run.outlet.name).strip('-')
        resp = HttpResponse(bytes(data), content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        resp['Content-Disposition'] = f'attachment; filename="{safe}-{name}.xlsx"'
        return resp
