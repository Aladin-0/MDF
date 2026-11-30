"""
The import as Settings -> Import from Marg runs it: the three phases (stock, parties, books) in ONE transaction.

    check   everything is loaded, measured and then rolled back: the preview the user reviews
    apply   the same, kept

A failure anywhere leaves the outlet exactly as it was (one transaction; the command-line phases were three, so a
failure in the last one used to leave an outlet with no books). The transaction runs at REPEATABLE READ so the
"other outlets did not change" check compares one consistent picture even while another outlet keeps billing.

Who may be replaced: an outlet is locked as soon as it has anything the importer did not write (`lock_reason`):
documents, customers, suppliers, ledgers, stock created after the last import, or, with no import on record, at all.
There is no override on the screen.
"""
import gzip
import re
import hashlib
import io
import logging
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from django.apps import apps as django_apps
from django.core.cache import cache
from django.db import OperationalError, connection, transaction
from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.core.models import Outlet

from . import apply as A
from . import books as B
from . import files, parties, report
from . import plan as P
from .apply import ImportRefused

log = logging.getLogger(__name__)

PROGRESS_TTL = 3600
BUSY_TTL = 30 * 60
ZERO = Decimal('0')


def gz(data: bytes) -> bytes:
    return gzip.compress(data, compresslevel=6)


def ungz(data) -> bytes:
    return gzip.decompress(bytes(data))


def say(run_id, text: str) -> None:
    """What the import is doing now, for the screen's progress line (the run row itself is inside the transaction)."""
    cache.set(f'marg-import:progress:{run_id}', text, PROGRESS_TTL)


def progress_of(run_id) -> str:
    return cache.get(f'marg-import:progress:{run_id}') or ''


def busy_key(outlet_id) -> str:
    return f'marg-import:busy:{outlet_id}'


# ── who may be replaced ──────────────────────────────────────────────────────────────────────────────────────────

LOCK_MODELS = [         # (model, words, path to the outlet): everything an import would delete that MediFlow users make
    ('billing.SaleInvoice', 'sale bills', 'outlet'), ('billing.SalesReturn', 'sale returns', 'outlet'),
    ('billing.DraftInvoice', 'draft bills', 'outlet'), ('billing.Quotation', 'quotations', 'outlet'),
    ('purchases.PurchaseInvoice', 'purchases', 'outlet'), ('purchases.PurchaseOrder', 'purchase orders', 'outlet'),
    ('accounts.Voucher', 'vouchers', 'outlet'), ('accounts.JournalEntry', 'journal entries', 'outlet'),
    ('accounts.DebitNote', 'purchase returns', 'outlet'), ('accounts.CreditNote', 'credit notes', 'outlet'),
    ('billing.InvoicePayment', 'bill payments', 'outlet'), ('billing.ReceiptEntry', 'receipts', 'outlet'),
    ('billing.PaymentEntry', 'payments', 'outlet'), ('billing.ExpenseEntry', 'expenses', 'outlet'),
    ('accounts.PostDatedCheque', 'post-dated cheques', 'customer__outlet'),
    ('inventory.StockAdjustment', 'stock adjustments', 'outlet'), ('inventory.Batch', 'stock batches', 'outlet'),
    ('accounts.Customer', 'customers', 'outlet'), ('purchases.Distributor', 'suppliers', 'outlet'),
]
STALE_AFTER = timedelta(minutes=25)        # longer than the task's hard time limit (21 min): such a run is not running any more


def last_import(outlet):
    from apps.inventory.models import MargImportRun
    return MargImportRun.objects.filter(outlet=outlet, status=MargImportRun.DONE).order_by('-applied_at').first()


def lock_reason(outlet) -> str:
    """'' when the importer may replace this outlet's books, else why not, in plain words."""
    from apps.accounts.models import Ledger
    last = last_import(outlet)
    since = last.applied_at if last else None
    found = []
    for label, words, path in LOCK_MODELS:
        qs = django_apps.get_model(label)._base_manager.filter(**{path: outlet})
        if since:
            qs = qs.filter(created_at__gt=since)
        n = qs.count()
        if n:
            found.append(f'{n} {words}')
    ledgers = Ledger.objects.filter(outlet=outlet).exclude(id__in=parties.builtin_ledgers(outlet).values('id'))
    if since:
        ledgers = ledgers.filter(created_at__gt=since)
    n = ledgers.count()
    if n:
        found.append(f'{n} ledgers')
    if not found:
        return ''
    what = ', '.join(found[:5])
    if last:
        return (f'{outlet.name} has started working in MediFlow since the last import on {since:%d-%b-%Y} '
                f'({what} made after it). Importing again would delete them, so the import is locked.')
    return (f'{outlet.name} already has data that this importer did not load ({what}). Importing would replace it, '
            f'so the import is locked for this outlet.')


# ── the files ────────────────────────────────────────────────────────────────────────────────────────────────────

@dataclass
class Inputs:
    company: str
    items: list
    groups: list
    ledgers: list
    vouchers: list
    notes: list
    sheet: object
    answers: object


def check_texts(master: str, daybook: str) -> None:
    """Refuse the wrong file (or the files swapped) in words the user understands."""
    def has(text, tag):          # the element itself, not <STOCKITEMNAME> / <LEDGERNAME> / <VOUCHERNUMBER> inside a bill
        return re.search(rf'<{tag}[\s>]', text) is not None
    if not (has(master, 'STOCKITEM') and has(master, 'LEDGER')):
        if has(master, 'VOUCHER'):
            raise files.MargFileError('The file chosen as the MASTER file is the daybook. Please swap the two files.')
        raise files.MargFileError('The master file is not Marg\'s "All Masters" export (it has no items or ledgers).')
    if not has(daybook, 'VOUCHER'):
        if has(daybook, 'STOCKITEM'):
            raise files.MargFileError('The file chosen as the DAYBOOK file is the master file. Please choose the daybook export.')
        raise files.MargFileError('The daybook file is not Marg\'s daybook export (it has no bills).')


def company_check(outlet, master_co: str, daybook_co: str, stock_co: str) -> str:
    """The one Marg company all three files are from, and the one this outlet is linked to. Raises otherwise."""
    if files.company_key(master_co) != files.company_key(daybook_co):
        raise files.MargFileError(f'The master file is from "{master_co}" but the daybook is from "{daybook_co}". All three files must be from the same Marg company.')
    if files.company_key(stock_co) and files.company_key(stock_co) != files.company_key(master_co):
        raise files.MargFileError(f'The stock report is from "{stock_co}" but the other files are from "{master_co}".')
    first = outlet.marg_imports.filter(status='done').exclude(company='').order_by('applied_at').values_list('company', flat=True).first()
    if first and files.company_key(first) != files.company_key(master_co):
        raise files.MargFileError(f'{outlet.name} is linked to the Marg company "{first}". These files are from "{master_co}".')
    return master_co


def read_inputs(run) -> Inputs:
    master = ungz(run.master_gz).decode('latin-1')
    daybook = ungz(run.daybook_gz).decode('latin-1')
    check_texts(master, daybook)
    sheet = files.stock_from_bytes(ungz(run.stock_gz))
    company = company_check(run.outlet, files.company_of(master), files.company_of(daybook), sheet.company)
    items = files.parse_items(master)
    groups, ledgers = files.parse_masters(master)
    del master
    vouchers = files.parse_daybook(daybook)
    del daybook
    answers = report.read_answers(io.BytesIO(ungz(run.answers_gz))) if run.answers_gz else None
    return Inputs(company, items, groups, ledgers, vouchers, files.notes_from_vouchers(vouchers), sheet, answers)


def hash_files(*blobs: bytes) -> str:
    h = hashlib.sha256()
    for b in blobs:
        h.update(hashlib.sha256(b).digest())
    return h.hexdigest()


# ── what an outlet holds (before / after) ────────────────────────────────────────────────────────────────────────

def _f(v):
    return float(v or 0)


def outlet_snapshot(outlet, user, start: date, end: date) -> dict:
    """The numbers the preview compares, read from the database exactly as the screens read them."""
    from apps.accounts.models import Customer, Ledger, Voucher
    from apps.billing.models import SaleInvoice, SalesReturn
    from apps.inventory.models import Batch, StockLedger
    from apps.purchases.models import Distributor, PurchaseInvoice

    packs = landing = purchase = mrp = ZERO
    products = set()
    for strips, loose, size, pr, lr, m, pid in Batch.objects.filter(outlet=outlet, is_active=True).values_list(
            'qty_strips', 'qty_loose', 'pack_size', 'purchase_rate', 'landing_rate', 'mrp', 'product_id'):
        q = Decimal(strips or 0) + Decimal(loose or 0) / Decimal(size or 1)
        if q > 0:
            products.add(pid)
        packs += q
        purchase += q * (pr or ZERO)
        landing += q * (lr or pr or ZERO)
        mrp += q * (m or ZERO)
    sales = SaleInvoice.objects.filter(outlet=outlet, is_cancelled=False, is_return=False).aggregate(
        n=Count('id'), t=Sum('grand_total'), c=Sum('cgst_amount'), s=Sum('sgst_amount'), i=Sum('igst_amount'))
    returns = SalesReturn.objects.filter(outlet=outlet).aggregate(n=Count('id'), t=Sum('total_amount'))
    buys = PurchaseInvoice.objects.filter(outlet=outlet).aggregate(n=Count('id'), t=Sum('grand_total'))
    led = Ledger.objects.filter(outlet=outlet)

    def positive(group):
        return _f(sum((max(cb, ZERO) for cb in led.filter(group__name=group).values_list('current_balance', flat=True)), ZERO))
    out = {
        'productsInStock': len(products),
        'batches': Batch.objects.filter(outlet=outlet, is_active=True).count(),
        'stockPacks': _f(round(packs, 2)),
        'stockValueLanding': _f(round(landing, 2)), 'stockValuePurchase': _f(round(purchase, 2)), 'stockValueMrp': _f(round(mrp, 2)),
        'openingStock': _f(StockLedger.objects.filter(outlet=outlet, txn_type='OPENING').aggregate(v=Sum('value_in'))['v']),
        'customers': Customer.objects.filter(outlet=outlet).count(),
        'creditCustomers': led.filter(group__name='Sundry Debtors', linked_customer__isnull=False).count(),
        'suppliers': Distributor.objects.filter(outlet=outlet).count(),
        'ledgers': led.count(),
        'saleBills': sales['n'] or 0, 'salesTotal': _f(sales['t']),
        'gstCollected': _f((sales['c'] or 0) + (sales['s'] or 0) + (sales['i'] or 0)),
        'saleReturns': returns['n'] or 0, 'saleReturnsTotal': _f(returns['t']),
        'purchases': buys['n'] or 0, 'purchasesTotal': _f(buys['t']),
        'vouchers': Voucher.objects.filter(outlet=outlet).count(),
        'customerDues': positive('Sundry Debtors'), 'supplierDues': positive('Sundry Creditors'),
        'cashAndBank': _f(led.filter(group__name__in=('Cash in Hand', 'Bank Accounts')).aggregate(v=Sum('current_balance'))['v']),
    }
    out.update(profit_and_loss(outlet, user, start, end))
    return out


def profit_and_loss(outlet, user, start: date, end: date) -> dict:
    """The P&L screen's own figures (its view, called in this transaction), so the preview says what the P&L will say."""
    try:
        from rest_framework.test import APIRequestFactory, force_authenticate
        from apps.accounts.voucher_views import ProfitLossView
        request = APIRequestFactory().get('/', {'outlet_id': str(outlet.id), 'from_date': start.isoformat(), 'to_date': end.isoformat()})
        force_authenticate(request, user=user)
        data = ProfitLossView.as_view()(request).data
        s = data.get('summary') or {}
        return {'plSales': _f(s.get('total_sales')), 'plPurchases': _f(s.get('total_purchases')), 'plClosingStock': _f(s.get('closing_stock')),
                'plGrossProfit': _f(s.get('gross_profit')), 'plNetProfit': _f(s.get('net_profit'))}
    except Exception:          # the preview must never fail because of a report
        log.warning('marg import: P&L for the preview failed', exc_info=True)
        return {}


# ── what the user must know ──────────────────────────────────────────────────────────────────────────────────────

ISSUE_WORDS = {
    P.MRP_MISSING: 'MRP missing', P.QTY_UNCLEAR: 'Loose pieces not clear', P.NEGATIVE_STOCK: 'Minus stock (not loaded)',
    P.COST_ABOVE_MRP: 'Cost higher than MRP', P.COST_PER_PIECE: 'Cost looks per piece', P.TAX_MISSING: 'HSN or GST missing',
}


def _issue_detail(i) -> str:
    r = i.row
    if i.kind == P.MRP_MISSING:
        return 'No MRP in Marg: cannot be billed until it is filled in'
    if i.kind == P.QTY_UNCLEAR:
        return f'Marg shows {format(r.stock.normalize(), "f")}' + (f' (1 pack = {i.detail["pack_size"]})' if i.detail.get('pack_size', 1) > 1 else '')
    if i.kind == P.NEGATIVE_STOCK:
        return f'Marg shows {format(r.stock.normalize(), "f")}'
    if i.kind == P.COST_ABOVE_MRP:
        return f'Cost Rs {i.detail["landing"]} is more than MRP Rs {i.detail["mrp"]}'
    if i.kind == P.COST_PER_PIECE:
        return f'Cost Rs {i.detail["landing"]} for a pack of {i.detail["pack_size"]} (MRP Rs {i.detail["mrp"]})'
    if i.kind == P.TAX_MISSING:
        return 'In stock now' if i.detail.get('in_stock') else 'Not in stock'
    return ''


def problems_of(plan, pplan, books) -> dict:
    issues = {}
    for kind, label in ISSUE_WORDS.items():
        found = plan.of(kind)
        if found:
            issues[kind] = {'label': label, 'count': len(found), 'blocksBilling': kind in (P.MRP_MISSING, P.COST_ABOVE_MRP),
                            'rows': [{'product': i.product, 'batch': i.row.batch if i.row else '', 'detail': _issue_detail(i)} for i in found[:500]]}
    fixes = {}
    for kind, label in (('rounding', 'Paise round-off Marg did not book'), ('double', 'Items Marg wrote twice (kept once)'),
                        ('difference', 'Bills that do not add up in Marg (for the accountant)'), ('renumbered', 'Voucher numbers Marg used twice')):
        fx = books.of(kind)
        if fx:
            fixes[kind] = {'label': label, 'count': len(fx), 'amount': _f(sum((abs(f.amount) for f in fx), ZERO))}
    return {
        'issues': issues, 'fixes': fixes,
        'questions': len(report.shop_questions(plan)),
        'notes': (plan.notes + pplan.notes)[:50],
        'batchesWithoutSupplier': sum(pplan.unknown_suppliers.values()),
    }


# ── the run ──────────────────────────────────────────────────────────────────────────────────────────────────────

def _xlsx(writer, *args) -> bytes:
    buf = io.BytesIO()
    writer(*args, buf)
    return buf.getvalue()


def execute(run, apply: bool, user) -> dict:
    """Load everything in one transaction; roll it back unless `apply`. Returns what the preview shows and the forms."""
    say(run.id, 'Reading the files')
    inputs = read_inputs(run)
    outlet = run.outlet
    on = inputs.sheet.as_on
    start, end = date(on.year if on.month >= 4 else on.year - 1, 4, 1), max(date.today(), on)
    result = {'company': inputs.company, 'stock_date': on}
    outer = connection.in_atomic_block
    try:
        with transaction.atomic():
            if not outer:
                with connection.cursor() as cur:
                    cur.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
            Outlet.objects.select_for_update().get(pk=outlet.pk)        # one import at a time per outlet
            locked = lock_reason(outlet)
            if locked:      # not even a check: it would delete and reload the outlet's books inside a transaction
                raise ImportRefused(locked)
            say(run.id, 'Reading what MediFlow holds now')
            before = outlet_snapshot(outlet, user, start, end)
            others = parties.others_fingerprint(outlet)

            say(run.id, 'Loading the stock')
            plan = P.build_plan(outlet, inputs.items, inputs.sheet, inputs.answers)
            result['shop_form'] = _xlsx(report.write_shop_form, plan)
            result['report_xlsx'] = _xlsx(report.write_workbook, plan)
            A.apply_products(plan)
            A.replace_stock(plan)
            A.verify(plan)

            say(run.id, 'Loading ledgers, customers and suppliers')
            pplan = parties.build_party_plan(outlet, inputs.groups, inputs.ledgers, inputs.notes, inputs.sheet)
            stock = parties.outlet_stock_fingerprint(outlet)
            parties.purge(outlet)
            parties.tidy_twins(inputs.items)
            parties.rebuild(pplan)
            parties.verify(pplan)

            say(run.id, 'Loading bills, purchases and vouchers')
            books = B.build_books(outlet, inputs.vouchers)
            B.purge_books(outlet)
            B.write_books(books, B.Ledgers(outlet), B.History(outlet, books), made_by=user)
            B.settle(outlet)
            B.verify(books)
            if parties.outlet_stock_fingerprint(outlet) != stock:
                raise ImportRefused('The stock changed while the books were being loaded.')
            if parties.others_fingerprint(outlet) != others:
                raise ImportRefused('Another outlet would change. Nothing was saved.')

            say(run.id, 'Adding up the result')
            after = outlet_snapshot(outlet, user, start, end)
            result['accountant_form'] = _xlsx(report.write_accountant_form, books, outlet.name)
            result['preview'] = {
                'company': inputs.company, 'stockDate': on.isoformat(), 'period': {'from': start.isoformat(), 'to': end.isoformat()},
                'now': before, 'marg': after, 'locked': locked, 'problems': problems_of(plan, pplan, books),
                'marg_counts': dict(books.counts),
            }
            if not apply:
                transaction.set_rollback(True)
    except OperationalError as e:
        if 'could not serialize' in str(e).lower():
            raise ImportRefused('Someone changed the same data at the same moment. Please press the button again.')
        raise
    return result


def expire_stale(outlet) -> int:
    """A run left waiting / checking / importing past the time limit (a worker restart): failed, so the screen does not spin forever."""
    from apps.inventory.models import MargImportRun
    return MargImportRun.objects.filter(
        outlet=outlet, status__in=(MargImportRun.QUEUED, MargImportRun.CHECKING, MargImportRun.IMPORTING),
        status_at__lt=timezone.now() - STALE_AFTER,
    ).update(status=MargImportRun.FAILED, status_at=timezone.now(),
             error='The server stopped before this finished. Nothing was saved. Please try again.')


def run_job(run_id, apply: bool, user_id) -> None:
    """The background job: statuses on the run row (outside the import's transaction), the import itself inside it."""
    from apps.accounts.models import Staff
    from apps.inventory.models import MargImportRun
    run = MargImportRun.objects.select_related('outlet').get(id=run_id)
    user = Staff.objects.filter(id=user_id).first() or run.created_by
    if not cache.add(busy_key(run.outlet_id), str(run.id), BUSY_TTL):
        MargImportRun.objects.filter(id=run.id, status=MargImportRun.QUEUED).update(
            status=MargImportRun.FAILED, status_at=timezone.now(), error='Another import of this outlet is running. Please wait for it to finish.')
        return
    # start only a run that is still waiting (not one started twice, nor one already given up as stuck)
    started = MargImportRun.objects.filter(id=run.id, status=MargImportRun.QUEUED).update(
        status=MargImportRun.IMPORTING if apply else MargImportRun.CHECKING, status_at=timezone.now(), error='')
    if not started:
        cache.delete(busy_key(run.outlet_id))
        return
    try:
        try:
            result = execute(run, apply, user)
        except (ImportRefused, files.MargFileError) as e:
            MargImportRun.objects.filter(id=run.id).update(status=MargImportRun.FAILED, status_at=timezone.now(), error=str(e)[:4000])
            return
        except Exception as e:
            log.exception('marg import %s failed', run.id)
            name = e.__class__.__name__
            words = 'The import took too long and was stopped.' if name == 'SoftTimeLimitExceeded' else f'Something went wrong ({name}). Nothing was saved.'
            MargImportRun.objects.filter(id=run.id).update(status=MargImportRun.FAILED, status_at=timezone.now(), error=words)
            return
        now = timezone.now()
        fields = dict(status_at=now, preview=result['preview'], company=result['company'], stock_date=result['stock_date'],
                      shop_form=result['shop_form'], accountant_form=result['accountant_form'], report_xlsx=result['report_xlsx'], error='')
        if apply:
            fields.update(status=MargImportRun.DONE, applied_at=now, applied_by=user)
        else:
            fields.update(status=MargImportRun.CHECKED, checked_at=now)
        MargImportRun.objects.filter(id=run.id).update(**fields)
        if apply:
            from apps.audit import recorder
            m = result['preview']['marg']
            recorder.safe_record('data.imported', actor=user, outlet=run.outlet, entity_type='MargImportRun', entity_id=str(run.id),
                                 entity_label=f'Marg import {result["company"]}',
                                 ctx={'what': f'the Marg books of {run.outlet.name} (stock of {result["stock_date"]:%d-%b-%Y})', 'count': m.get('saleBills', 0)},
                                 metadata={'company': result['company'], 'stock_date': result['stock_date'].isoformat(), 'batches': m.get('batches'),
                                           'sale_bills': m.get('saleBills'), 'purchases': m.get('purchases'), 'vouchers': m.get('vouchers')},
                                 module='data', action='IMPORT')
    finally:
        cache.delete(busy_key(run.outlet_id))
        say(run.id, '')
