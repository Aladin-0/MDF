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
from django.db.models import Count, Min, Q, Sum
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
    # an update adds to what the outlet has; only an import that REPLACED the outlet's data says "this data is the importer's"
    return MargImportRun.objects.filter(outlet=outlet, status=MargImportRun.DONE, mode__in=REPLACING).order_by('-applied_at').first()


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
    choices: object


FULL, STOCK, BOOKS, UPDATE_STOCK, UPDATE_MASTER, UPDATE_BOOKS = 'full', 'stock', 'books', 'update_stock', 'update_master', 'update_books'
UPDATES = (UPDATE_STOCK, UPDATE_MASTER, UPDATE_BOOKS)
REPLACING = (FULL, STOCK, BOOKS)        # imports that replace the outlet's data (the lock is about these)
MODE_WORDS = {
    UPDATE_STOCK: 'Stock update (nothing is deleted; only the changes you chose)',
    UPDATE_MASTER: 'Customers, suppliers, ledgers and products update (nothing is deleted; balances are not touched)',
    UPDATE_BOOKS: 'Bills update (only bills MediFlow does not have are added; nothing is deleted)',
    FULL: 'Everything: stock, customers, suppliers, ledgers and bills',
    STOCK: 'Only the stock (customers, suppliers, ledgers and bills stay as they are)',
    BOOKS: 'Only customers, suppliers, ledgers and bills (the stock stays as it is)',
}


def _has(text, tag):          # the element itself, not <STOCKITEMNAME> / <LEDGERNAME> / <VOUCHERNUMBER> inside a bill
    return re.search(rf'<{tag}[\s>]', text) is not None


def check_master(master: str) -> None:
    if not (_has(master, 'STOCKITEM') and _has(master, 'LEDGER')):
        if _has(master, 'VOUCHER'):
            raise files.MargFileError('The file chosen as the MASTER file is the daybook. Please swap the two files.')
        raise files.MargFileError('The master file is not Marg\'s "All Masters" export (it has no items or ledgers).')


def check_daybook(daybook: str) -> None:
    if not _has(daybook, 'VOUCHER'):
        if _has(daybook, 'STOCKITEM'):
            raise files.MargFileError('The file chosen as the DAYBOOK file is the master file. Please choose the daybook export.')
        raise files.MargFileError('The daybook file is not Marg\'s daybook export (it has no bills).')


def check_texts(master: str, daybook: str) -> None:
    """Refuse the wrong file (or the files swapped) in words the user understands."""
    check_master(master)
    check_daybook(daybook)


LABELS = {'master': 'master file', 'daybook': 'daybook', 'stock': 'stock report'}


def company_check(outlet, found: dict) -> str:
    """The one Marg company the files are from ({'master': name, ...}; blanks ignored), and the one this outlet is linked to."""
    named = [(k, v) for k, v in found.items() if files.company_key(v)]
    if not named:
        raise files.MargFileError('The files do not say which Marg company they are from. Please export them again from Marg.')
    first_label, company = named[0]
    for label, name in named[1:]:
        if files.company_key(name) != files.company_key(company):
            raise files.MargFileError(f'The {LABELS[first_label]} is from "{company}" but the {LABELS[label]} is from "{name}". '
                                      f'All files must be from the same Marg company.')
    linked = outlet.marg_imports.filter(status='done').exclude(company='').order_by('applied_at').values_list('company', flat=True).first()
    if linked and files.company_key(linked) != files.company_key(company):
        raise files.MargFileError(f'{outlet.name} is linked to the Marg company "{linked}". These files are from "{company}".')
    return company


def stock_sha(stock_bytes) -> str:
    return hashlib.sha256(stock_bytes).hexdigest() if stock_bytes else ''


def carry_choices(previous: dict, new_stock_sha: str) -> dict:
    """
    The choices / corrections of the outlet's last run, for its next one. A loose-piece count or a shelf count answers one
    day's stock report: when the stock report is a different one, those answers (typed or from the shop's form) are
    dropped; MRP, cost, HSN and GST are facts about the item and stay.
    """
    c = dict(previous or {})
    if new_stock_sha and c.get('qtyFor') != new_stock_sha:
        kept = ({k: v for k, v in e.items() if k not in ('loose', 'stock')} for e in (c.get('edits') or []))
        c['edits'] = [e for e in kept if set(e) - {'kind', 'product', 'batch'}]      # an edit left with no value goes
        c['formQty'] = False         # the shop form's LOOSE / COUNT answers were for another stock report
        c['qtyFor'] = new_stock_sha
    return c


def apply_edits(answers, edits) -> object:
    """The user's corrections typed on the screen, on top of the shop's form (the screen wins)."""
    for e in edits or []:
        bkey = P.batch_key(e.get('product', ''), e.get('batch', ''))
        if e.get('mrp') is not None:
            answers.mrp[bkey] = Decimal(str(e['mrp']))
        if e.get('cost') is not None:
            answers.cost[bkey] = Decimal(str(e['cost']))
        if e.get('loose') is not None:
            answers.loose[bkey] = int(e['loose'])
        if e.get('stock') is not None:
            answers.stock[bkey] = int(e['stock'])
        if e.get('hsn') or e.get('gst') is not None:
            answers.tax[bkey[0]] = ((e.get('hsn') or '').strip(), Decimal(str(e['gst'])) if e.get('gst') is not None else None)
    return answers


def read_inputs(run) -> Inputs:
    master = ungz(run.master_gz).decode('latin-1') if run.master_gz else ''
    daybook = ungz(run.daybook_gz).decode('latin-1') if run.daybook_gz and run.mode not in (STOCK, UPDATE_STOCK, UPDATE_MASTER) else ''
    if master:
        check_master(master)
    if daybook:
        check_daybook(daybook)
    sheet = files.stock_from_bytes(ungz(run.stock_gz)) if run.stock_gz and run.mode != UPDATE_MASTER else None
    company = company_check(run.outlet, {'master': files.company_of(master) if master else '',
                                         'daybook': files.company_of(daybook) if daybook else '',
                                         'stock': sheet.company if sheet else ''})
    items = files.parse_items(master) if master else []
    groups, ledgers = files.parse_masters(master) if master else ([], [])
    del master
    vouchers = files.parse_daybook(daybook) if daybook else []
    del daybook
    answers = report.read_answers(io.BytesIO(ungz(run.answers_gz))) if run.answers_gz else P.Answers()
    if (run.choices or {}).get('formQty') is False:     # the form answered another stock report's quantities
        answers.loose.clear()
        answers.stock.clear()
    answers = apply_edits(answers, (run.choices or {}).get('edits'))
    return Inputs(company, items, groups, ledgers, vouchers, files.notes_from_vouchers(vouchers), sheet, answers,
                  P.Choices.from_json(run.choices))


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
        'batchesWithSupplier': Batch.objects.filter(outlet=outlet, is_active=True, supplier__isnull=False).count(),
        # the cost old bills' lines carry (their MARG-HISTORY batches): what the Gross Profit report reads
        'historyCost': _f(Batch.objects.filter(outlet=outlet, batch_no=B.HISTORY_BATCH).aggregate(v=Sum('purchase_rate'))['v']),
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
        found = plan.of(kind) if plan else []
        if found:
            issues[kind] = {'label': label, 'count': len(found), 'blocksBilling': kind in (P.MRP_MISSING, P.COST_ABOVE_MRP),
                            'rows': [_issue_row(i) for i in found[:500]]}
    fixes = {}
    for kind, label in (('rounding', 'Paise round-off Marg did not book'), ('double', 'Items Marg wrote twice (kept once)'),
                        ('difference', 'Bills that do not add up in Marg (for the accountant)'), ('renumbered', 'Voucher numbers Marg used twice')):
        fx = books.of(kind) if books else []
        if fx:
            fixes[kind] = {'label': label, 'count': len(fx), 'amount': _f(sum((abs(f.amount) for f in fx), ZERO))}
    differences, filled = {}, {}
    size_changes = sum(1 for d in (plan.differences if plan else []) if d['field'] in P.INFO_FIELDS)
    for d in (plan.differences if plan else []):
        if d['field'] in P.INFO_FIELDS:
            continue
        g = differences.setdefault(d['field'], {'label': P.CHOICE_FIELDS[d['field']], 'count': 0, 'unchosen': 0, 'useMediflow': 0})
        g['count'] += 1
        g['useMediflow'] += d['use'] == P.MEDIFLOW
        g['unchosen'] += (plan.choices.use.get(d['field']) == P.EACH and not d['chosen'])
    for f in (plan.filled if plan else []):
        filled[f['field']] = filled.get(f['field'], 0) + 1
    return {
        'issues': issues, 'fixes': fixes,
        'questions': len(report.shop_questions(plan)) if plan else 0,
        'notes': ((plan.notes if plan else []) + (pplan.notes if pplan else []))[:50],
        'batchesWithoutSupplier': sum(pplan.unknown_suppliers.values()) if pplan else 0,
        'differences': differences, 'filled': filled, 'sizeChanges': size_changes,
    }


def _issue_row(i) -> dict:
    row = {'product': i.product, 'batch': i.row.batch if i.row else '', 'detail': _issue_detail(i)}
    if i.detail.get('suggest'):
        row['suggest'] = _f(i.detail['suggest'])
    if i.kind == P.QTY_UNCLEAR and i.detail.get('pack_size'):
        row['packSize'] = i.detail['pack_size']
    return row


def link_batch_suppliers(outlet, sheet) -> int:
    """Stock only: the new batches get their supplier from the stock report, among the suppliers the outlet already has."""
    from apps.inventory.models import Batch
    from apps.purchases.models import Distributor
    by_norm, by_key = {}, {}
    for d in Distributor.objects.filter(outlet=outlet).order_by('created_at'):
        by_norm[parties.norm(d.name)] = d
        by_key[P.name_key(d.name)] = d
    # the same reading of the sheet as Phase 2 (parties._plan_batch_suppliers), so a stock-only import links what a full one does
    rows = {(P.name_key(r.name), parties.norm(r.batch or 'NO-BATCH')): r.supplier for r in sheet.rows}
    linked = 0
    for b in Batch.objects.filter(outlet=outlet, is_active=True, supplier__isnull=True).select_related('product'):
        name = rows.get((P.name_key(b.product.name if b.product else ''), parties.norm(b.batch_no)))
        d = name and (by_norm.get(parties.norm(name)) or by_key.get(P.name_key(name)))
        if d:
            linked += Batch.objects.filter(id=b.id).update(supplier=d)
    return linked


def books_now(outlet) -> dict:
    """The sale bills the outlet holds now: an import that brings fewer (a short daybook) needs the user's yes."""
    from apps.billing.models import SaleInvoice
    agg = SaleInvoice.objects.filter(outlet=outlet).aggregate(n=Count('id'), first=Min('invoice_date'))
    first = agg['first']
    return {'bills': agg['n'] or 0, 'from': (first.date() if hasattr(first, 'date') else first).isoformat() if first else None}


# ── the run ──────────────────────────────────────────────────────────────────────────────────────────────────────

def _xlsx(writer, *args) -> bytes:
    buf = io.BytesIO()
    writer(*args, buf)
    return buf.getvalue()


def execute_update(run, apply: bool, user) -> dict:
    """Stock update: compare (writes nothing), or write the chosen changes in one transaction."""
    from . import stock_update as SU
    say(run.id, 'Reading the stock report')
    inputs = read_inputs(run)
    outlet = run.outlet
    choices = inputs.choices
    if not inputs.items:       # no master file at all: Marg gave no HSN / GST, MediFlow's products are the only source
        choices = P.Choices(use=choices.use, fill_blanks=True, picks=choices.picks)
    plan = P.build_plan(outlet, inputs.items, inputs.sheet, inputs.answers, choices)
    result = {'company': inputs.company, 'stock_date': inputs.sheet.as_on, 'shop_form': None, 'report_xlsx': None,
              'accountant_form': None}
    base = {'company': inputs.company, 'stockDate': inputs.sheet.as_on.isoformat(), 'mode': UPDATE_STOCK,
            'modeWords': MODE_WORDS[UPDATE_STOCK], 'reused': run.reused or {}, 'notes': plan.notes[:20], 'locked': ''}
    if not apply:
        say(run.id, 'Comparing with MediFlow\'s stock')
        rows = SU.compare(outlet, plan)
        now = SU.stock_now(outlet)
        result['differences'] = {'rows': rows, 'now': now}
        result['preview'] = {**base, 'stock': SU.summary(rows, run.choices or {}, now)}
        return result
    stored = run.differences or {}
    rows = stored.get('rows') or []
    try:
        with transaction.atomic():       # read committed: each changed batch is locked and its count re-read (stock_update)
            # one import at a time per outlet; "no key" so the counter can keep saving bills (their rows only share the key)
            Outlet.objects.select_for_update(no_key=True).get(pk=outlet.pk)
            others = parties.others_fingerprint(outlet)
            say(run.id, 'Updating the stock')
            done = SU.apply_update(run, rows, run.choices or {}, plan, user)
            if parties.others_fingerprint(outlet) != others:
                raise ImportRefused('Another outlet would change. Nothing was saved.')
            after = SU.stock_now(outlet)
    except OperationalError as e:
        if 'could not serialize' in str(e).lower() or 'deadlock' in str(e).lower():
            raise ImportRefused('Someone changed the same stock at the same moment. Please press the button again.')
        raise
    summary = SU.summary(rows, run.choices or {}, stored.get('now') or SU.stock_now(outlet))
    tidy = {k: round(v, 2) if isinstance(v, float) else v for k, v in after.items() if not k.startswith('_')}
    result['differences'] = {**stored, 'applied': done['changed']}
    result['preview'] = {**base, 'stock': summary, 'result': {
        'changed': sum(1 for d in done['changed'] if not d['created']), 'added': sum(1 for d in done['changed'] if d['created']),
        'productsCreated': done['productsCreated'], 'stockNow': tidy}}
    return result


def execute_master_update(run, apply: bool, user) -> dict:
    """Customers / suppliers / ledgers / products update: compare (writes nothing), or write the chosen ones in one transaction."""
    from . import master_update as MU
    say(run.id, 'Reading the master file')
    inputs = read_inputs(run)
    outlet = run.outlet
    result = {'company': inputs.company, 'stock_date': None, 'shop_form': None, 'report_xlsx': None, 'accountant_form': None}
    base = {'company': inputs.company, 'stockDate': None, 'mode': UPDATE_MASTER, 'modeWords': MODE_WORDS[UPDATE_MASTER],
            'reused': run.reused or {}, 'notes': [], 'locked': ''}
    say(run.id, 'Comparing with MediFlow')
    rows, pplan, plan = MU.compare(outlet, inputs.groups, inputs.ledgers, inputs.items)
    base['notes'] = (pplan.notes + plan.notes)[:20]
    if not apply:
        result['differences'] = {'rows': rows}
        result['preview'] = {**base, 'master': MU.summary(rows, run.choices or {})}
        return result
    stored = (run.differences or {}).get('rows') or []
    now_keys = {r['key']: r['kind'] for r in rows}
    moved = [r['name'] for r in stored if now_keys.get(r['key']) != r['kind']]
    if moved:
        raise ImportRefused(f'MediFlow changed since the check ({", ".join(moved[:5])}). Please compare again.')
    try:
        with transaction.atomic():
            Outlet.objects.select_for_update(no_key=True).get(pk=outlet.pk)
            others = parties.others_fingerprint(outlet)
            say(run.id, 'Adding and updating')
            done = MU.apply_update(run, stored, run.choices or {}, pplan, plan)
            if parties.others_fingerprint(outlet) != others:
                raise ImportRefused('Another outlet would change. Nothing was saved.')
    except OperationalError as e:
        if 'deadlock' in str(e).lower():
            raise ImportRefused('Someone changed the same data at the same moment. Please press the button again.')
        raise
    result['differences'] = {'rows': stored, 'applied': done['added']}
    result['preview'] = {**base, 'master': MU.summary(stored, run.choices or {}), 'result': done['done']}
    result['choices'] = {**(run.choices or {}), 'known': MU.remembered(stored, run.choices or {}, (run.choices or {}).get('known'))}
    return result


def execute_books_update(run, apply: bool, user) -> dict:
    """Bills update: compare (writes nothing), or add the chosen vouchers in one transaction."""
    from . import books_update as BU
    say(run.id, 'Reading the daybook')
    inputs = read_inputs(run)
    outlet = run.outlet
    books = B.build_books(outlet, inputs.vouchers)
    result = {'company': inputs.company, 'stock_date': None, 'shop_form': None, 'report_xlsx': None, 'accountant_form': None}
    days = [v.day for v in inputs.vouchers]
    base = {'company': inputs.company, 'stockDate': None, 'mode': UPDATE_BOOKS, 'modeWords': MODE_WORDS[UPDATE_BOOKS],
            'reused': run.reused or {}, 'notes': [], 'locked': '',
            'period': {'from': min(days).isoformat(), 'to': max(days).isoformat()} if days else None}
    say(run.id, 'Comparing with MediFlow\'s bills')
    rows = BU.compare(outlet, books)
    if not apply:
        choices = dict(run.choices or {})
        if 'since' not in choices:          # first check: the day MediFlow's own bills start
            since = BU.mediflow_since(outlet)
            choices['since'] = since.isoformat() if since else None
        base['mediflowSince'] = choices['since']
        result['differences'] = {'rows': rows}
        result['choices'] = choices
        result['preview'] = {**base, 'books': BU.summary(rows, choices)}
        return result
    stored = (run.differences or {}).get('rows') or []
    now = {r['key']: r['kind'] for r in rows}
    choices = run.choices or {}
    moved = [r['number'] for r in stored if BU.is_change(r, BU.choice_of(r, choices)) and now.get(r['key']) != r['kind']]
    if moved:
        raise ImportRefused(f'Since the check, MediFlow got some of these bills ({", ".join(moved[:5])}). Please compare again.')
    try:
        with transaction.atomic():
            Outlet.objects.select_for_update(no_key=True).get(pk=outlet.pk)
            others = parties.others_fingerprint(outlet)
            say(run.id, 'Adding the bills')
            done = BU.apply_update(run, stored, choices, books, user)
            if parties.others_fingerprint(outlet) != others:
                raise ImportRefused('Another outlet would change. Nothing was saved.')
    except OperationalError as e:
        if 'deadlock' in str(e).lower():
            raise ImportRefused('Someone changed the same data at the same moment. Please press the button again.')
        raise
    result['differences'] = {'rows': stored}
    result['preview'] = {**base, 'books': BU.summary(stored, choices), 'result': done}
    return result


def execute(run, apply: bool, user) -> dict:
    """Load the run's files in one transaction; roll it back unless `apply`. Returns what the preview shows and the forms."""
    if run.mode == UPDATE_BOOKS:
        return execute_books_update(run, apply, user)
    if run.mode == UPDATE_STOCK:
        return execute_update(run, apply, user)
    if run.mode == UPDATE_MASTER:
        return execute_master_update(run, apply, user)
    say(run.id, 'Reading the files')
    inputs = read_inputs(run)
    outlet, mode = run.outlet, run.mode
    sheet = inputs.sheet if mode in (FULL, STOCK) else None
    on = sheet.as_on if sheet else max((v.day for v in inputs.vouchers), default=date.today())
    start, end = date(on.year if on.month >= 4 else on.year - 1, 4, 1), max(date.today(), on)
    result = {'company': inputs.company, 'stock_date': sheet.as_on if sheet else None,
              'shop_form': None, 'report_xlsx': None, 'accountant_form': None, 'differences': []}
    outer = connection.in_atomic_block
    plan = pplan = books = None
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
            had = books_now(outlet)

            if mode in (FULL, STOCK):
                say(run.id, 'Loading the stock')
                choices = inputs.choices
                if not inputs.items:       # no master file at all: Marg gave no HSN / GST, MediFlow's products are the only source
                    choices = P.Choices(use=choices.use, fill_blanks=True, picks=choices.picks)
                plan = P.build_plan(outlet, inputs.items, sheet, inputs.answers, choices)
                if not inputs.items:
                    plan.notes.insert(0, 'No master file: HSN, GST and pack sizes come from MediFlow\'s products, and Marg\'s 1 April '
                                         'opening stock is not known (send the master file with the stock report next time).')
                result['shop_form'] = _xlsx(report.write_shop_form, plan)
                result['report_xlsx'] = _xlsx(report.write_workbook, plan)
                result['differences'] = plan.differences
                A.apply_products(plan)
                A.replace_stock(plan)
                A.verify(plan)
                if mode == STOCK:
                    link_batch_suppliers(outlet, sheet)

            shorter = None
            if mode in (FULL, BOOKS):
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
                sales = [v.day for v in inputs.vouchers if v.kind == 'Sales']
                new = {'bills': len(sales), 'from': min(sales).isoformat() if sales else None}
                if had['bills'] and (new['bills'] < had['bills'] or (had['from'] and (not new['from'] or new['from'] > had['from']))):
                    shorter = {'nowBills': had['bills'], 'nowFrom': had['from'], 'margBills': new['bills'], 'margFrom': new['from']}
                result['accountant_form'] = _xlsx(report.write_accountant_form, books, outlet.name)
                if inputs.sheet is not None:      # suppliers the bills added (purchase parties outside Marg's creditors) too
                    link_batch_suppliers(outlet, inputs.sheet)
            if parties.others_fingerprint(outlet) != others:
                raise ImportRefused('Another outlet would change. Nothing was saved.')

            say(run.id, 'Adding up the result')
            after = outlet_snapshot(outlet, user, start, end)
            problems = problems_of(plan, pplan, books)
            problems['shorterBooks'] = shorter
            problems['fillForced'] = mode in (FULL, STOCK) and not inputs.items      # no master: MediFlow's HSN / GST are the only ones
            result['preview'] = {
                'company': inputs.company, 'stockDate': sheet.as_on.isoformat() if sheet else None,
                'period': {'from': start.isoformat(), 'to': end.isoformat()},
                'mode': mode, 'modeWords': MODE_WORDS[mode], 'reused': run.reused or {},
                'now': before, 'marg': after, 'locked': locked, 'problems': problems,
                'marg_counts': dict(books.counts) if books else {},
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
                      shop_form=result['shop_form'], accountant_form=result['accountant_form'], report_xlsx=result['report_xlsx'],
                      differences=result['differences'], error='')
        if 'choices' in result:
            fields['choices'] = result['choices']
        if apply:
            fields.update(status=MargImportRun.DONE, applied_at=now, applied_by=user)
        else:
            fields.update(status=MargImportRun.CHECKED, checked_at=now)
        MargImportRun.objects.filter(id=run.id).update(**fields)
        if apply:
            from apps.audit import recorder
            m = result['preview'].get('marg') or {}
            if run.mode == UPDATE_STOCK:
                r = result['preview']['result']
                m = {'batches': r['changed'] + r['added']}
            elif run.mode == UPDATE_MASTER:
                r = result['preview']['result']
                m = {'batches': sum(r.values())}
            elif run.mode == UPDATE_BOOKS:
                m = {'batches': sum(result['preview']['result']['added'].values())}
            recorder.safe_record('data.imported', actor=user, outlet=run.outlet, entity_type='MargImportRun', entity_id=str(run.id),
                                 entity_label=f'Marg import {result["company"]}',
                                 ctx={'what': f'Marg data of {run.outlet.name} ({MODE_WORDS[run.mode].split(" (")[0].lower()})', 'count': m.get('batches', 0) if run.mode in (STOCK, *UPDATES) else m.get('saleBills', 0)},
                                 metadata={'company': result['company'], 'mode': run.mode, 'reused': run.reused or {},
                                           'stock_date': result['stock_date'].isoformat() if result['stock_date'] else None, 'batches': m.get('batches'),
                                           'sale_bills': m.get('saleBills'), 'purchases': m.get('purchases'), 'vouchers': m.get('vouchers')},
                                 module='data', action='IMPORT')
    finally:
        cache.delete(busy_key(run.outlet_id))
        say(run.id, '')
