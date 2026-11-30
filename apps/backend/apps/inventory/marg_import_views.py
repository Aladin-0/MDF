"""
Settings -> Import from Marg (super admin only). Upload the three Marg files, check them (a full trial load that is rolled
back: the preview), optionally upload the shop's filled-in form, then import. The work is done by the background job
(apps/inventory/tasks.py -> marg_import/run.py); these views only take the files, start the job and report on it.

  GET  /inventory/marg-import/?outletId=          lock state, linked Marg company, recent runs
  POST /inventory/marg-import/?outletId=          files: master, daybook, stock (each may be gzipped) -> starts a check
  GET  /inventory/marg-import/<id>/               one run: status, progress, the preview
  POST /inventory/marg-import/<id>/answers/       file: the shop's filled-in form -> checks again with the answers
  POST /inventory/marg-import/<id>/apply/         {confirm: <outlet name>, password, acceptOpenIssues} -> imports
  GET  /inventory/marg-import/<id>/files/<kind>/  kind = shop | accountant | report (Excel)
"""
from datetime import timedelta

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
from apps.inventory.marg_import import run as R
from apps.inventory.models import MargImportRun

PASSWORD_LIMITER = FailureLimiter('marg-import:password', limit=5, window=15 * 60)
CHECK_VALID_FOR = timedelta(hours=24)
BUSY = (MargImportRun.QUEUED, MargImportRun.CHECKING, MargImportRun.IMPORTING)
LIGHT = ('id', 'outlet_id', 'created_by__name', 'created_at', 'status', 'status_at', 'error', 'company', 'stock_date', 'checked_at', 'applied_at', 'applied_by__name')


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
    run = MargImportRun.objects.select_related('outlet', 'created_by', 'applied_by').defer('master_gz', 'daybook_gz', 'stock_gz').filter(id=run_id).first()
    if run is None or not user_can_access_outlet(request.user, run.outlet_id):
        return None
    return run


def _start(run, apply, user):
    from apps.inventory.tasks import marg_import_task
    R.say(run.id, 'Waiting to start')
    marg_import_task.delay(str(run.id), apply, user.id)


def _queue(run, apply, user, from_statuses) -> bool:
    """Move the run to QUEUED and start it, only if it is still in one of `from_statuses` (a double click starts it once)."""
    moved = MargImportRun.objects.filter(id=run.id, status__in=from_statuses).update(
        status=MargImportRun.QUEUED, status_at=timezone.now(), error='')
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
    if detail:
        out.update(progress=R.progress_of(run.id), preview=run.preview or None, hasAnswers=bool(run.answers_gz),
                   files={'shop': bool(run.shop_form), 'accountant': bool(run.accountant_form), 'report': bool(run.report_xlsx)})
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
            'locked': R.lock_reason(outlet), 'linkedCompany': linked or '', 'busy': _busy(outlet),
            'lastImport': run_json(last) if last else None, 'runs': [run_json(r) for r in runs],
        })

    def post(self, request):
        outlet = _outlet(request)
        if outlet is None:
            return _bad('Outlet not found', 'OUTLET_NOT_FOUND', status.HTTP_404_NOT_FOUND)
        if _busy(outlet):
            return _bad('An import of this outlet is already running. Please wait for it to finish.', 'BUSY', status.HTTP_409_CONFLICT)
        locked = R.lock_reason(outlet)
        if locked:          # even a check would delete and reload this outlet's books inside a transaction
            return _bad(locked, 'LOCKED', status.HTTP_409_CONFLICT)
        raw = {}
        for field, label in (('master', 'master'), ('daybook', 'daybook'), ('stock', 'stock report')):
            f = request.FILES.get(field)
            if f is None:
                return _bad(f'Please choose the {label} file.', 'FILE_MISSING')
            try:
                raw[field] = files.unpack(f.read(), 'stock' if field == 'stock' else label)
            except files.MargFileError as e:
                return _bad(str(e), 'BAD_FILE')
            except Exception:
                return _bad(f'The {label} file could not be read. Please export it again from Marg.', 'BAD_FILE')
        try:
            master_text, daybook_text = raw['master'].decode('latin-1'), raw['daybook'].decode('latin-1')
            R.check_texts(master_text, daybook_text)
            sheet = files.stock_from_bytes(raw['stock'])
            company = R.company_check(outlet, files.company_of(master_text), files.company_of(daybook_text), sheet.company)
        except files.MargFileError as e:
            return _bad(str(e), 'BAD_FILE')
        previous = MargImportRun.objects.filter(outlet=outlet, answers_gz__isnull=False).order_by('-created_at').values_list('answers_gz', flat=True).first()
        run = MargImportRun.objects.create(
            outlet=outlet, created_by=request.user, company=company, stock_date=sheet.as_on,
            files_sha256=R.hash_files(raw['master'], raw['daybook'], raw['stock']),
            master_gz=R.gz(raw['master']), daybook_gz=R.gz(raw['daybook']), stock_gz=R.gz(raw['stock']),
            answers_gz=bytes(previous) if previous else None,     # the shop's answers from the last time are applied again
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
        MargImportRun.objects.filter(id=run.id).update(answers_gz=R.gz(data))
        if not _queue(run, False, request.user, (MargImportRun.CHECKED, MargImportRun.FAILED)):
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
        locked = R.lock_reason(outlet)
        if locked:
            return _bad(locked, 'LOCKED', status.HTTP_409_CONFLICT)
        if (str(request.data.get('confirm') or '')).strip() != outlet.name:
            return _bad(f'Type the outlet\'s name exactly ("{outlet.name}") to confirm.', 'CONFIRM_NAME')
        problems = (run.preview or {}).get('problems', {}).get('issues', {})
        blocking = [v for v in problems.values() if v.get('blocksBilling')]
        if blocking and not request.data.get('acceptOpenIssues'):
            return _bad('Some items cannot be billed yet (missing MRP or cost above MRP). Tick the box to import anyway.', 'OPEN_ISSUES')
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
