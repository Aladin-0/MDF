"""
The GST figures of one finished document, stored as a `GSTTransactionSnapshot`. GSTR-1, GSTR-3B and the GSTR-2B
reconciliation are built from these rows only.

Life of a row:
  * `ensure_gst_snapshots` adds the row of every finished document that has none. Every report calls it before reading,
    so sales, sales returns, purchases and purchase returns are all in the returns.
  * Saving or deleting a document drops its row (`signals.py`), so the next report rebuilds it from the document as it
    is now (and does not rebuild it at all when the bill was cancelled).
  * Rows of documents nobody has touched since they were written are left alone. `manage.py rebuild_gst_snapshots`
    shows (and with --apply writes) what recalculating them would change.

Amounts and the tax type are READ from the document (what was billed), not worked out again from today's records.
"""
import logging
from calendar import monthrange
from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_FLOOR

from django.db import connection, transaction
from django.utils.timezone import localtime, is_aware

from apps.core.gst_state import (Supply, bill_is_interstate, code_from_gstin, code_from_state, decide_supply,
                                 outlet_state_code)
from apps.purchases.line_value import taxable_by_line
from apps.reports.itc import supplier_has_gstin
from apps.reports.models import GSTTransactionSnapshot

logger = logging.getLogger(__name__)

ZERO = Decimal('0')
CENT = Decimal('0.01')


def _get_local_date(dt):
    if not dt:
        return None
    if hasattr(dt, 'date'):
        if is_aware(dt):
            return localtime(dt).date()
        return dt.date()
    if isinstance(dt, str):
        return date.fromisoformat(dt[:10])
    return dt


def _split(gst, interstate):
    """(igst, cgst, sgst): the same rounding as the bill (CGST down, SGST the rest)."""
    if interstate:
        return gst, ZERO, ZERO
    cgst = (gst / 2).quantize(CENT, rounding=ROUND_FLOOR)
    return ZERO, cgst, gst - cgst


class _Tables:
    """The two breakdowns every snapshot carries: by rate, and by HSN."""

    def __init__(self):
        self.rates = defaultdict(lambda: {k: ZERO for k in ('taxable_amount', 'igst', 'cgst', 'sgst', 'cess')})
        self.hsn = {}

    def add(self, rate, hsn, taxable, igst, cgst, sgst, qty, cess=ZERO):
        rate = Decimal(rate or 0).quantize(CENT)
        hsn = (hsn or '').strip() or '0000'
        rate_val = float(rate)
        shown = f"{int(rate_val)}" if rate_val.is_integer() else f"{rate_val:.2f}"
        row = self.hsn.setdefault(f"{hsn}_{shown}_PAC", {
            'taxable_amount': ZERO, 'igst': ZERO, 'cgst': ZERO, 'sgst': ZERO, 'cess': ZERO, 'qty': ZERO,
            'uqc': 'PAC', 'rate': rate_val, 'hsn_code': hsn})
        for target in (self.rates[str(rate)], row):
            target['taxable_amount'] += taxable
            target['igst'] += igst
            target['cgst'] += cgst
            target['sgst'] += sgst
            target['cess'] += cess
        row['qty'] += qty

    def as_json(self):
        def plain(table):
            return {k: {sk: float(sv) if isinstance(sv, Decimal) else sv for sk, sv in v.items()} for k, v in table.items()}
        return {'items_by_rate': plain(self.rates), 'hsn_summary': plain(self.hsn)}


def _add_header_only(tables, taxable, gst, interstate, cess=ZERO, split=None):
    """A bill with figures but no item lines (an imported accounting-only bill): its tax must still be in the return."""
    taxable, gst = taxable or ZERO, gst or ZERO
    if taxable <= 0 and gst <= 0:
        return
    rate = (gst * 100 / taxable).quantize(CENT) if taxable > 0 else ZERO
    igst, cgst, sgst = split or _split(gst, interstate)
    tables.add(rate, '', taxable, igst, cgst, sgst, ZERO, cess or ZERO)


def _booked_interstate(outlet, source_type, document_id):
    """What the books say a purchase was taxed as: True (IGST), False (CGST / SGST), None (no tax booked)."""
    from apps.accounts.models import JournalLine
    names = [n.upper() for n in JournalLine.objects.filter(
        journal_entry__outlet=outlet, journal_entry__source_type=source_type, journal_entry__source_id=document_id,
    ).values_list('ledger__name', flat=True)]
    if any('IGST' in n for n in names):
        return True
    if any('CGST' in n or 'SGST' in n for n in names):
        return False
    return None


def _packs(qty_units, pack_size):
    return (Decimal(qty_units) / Decimal(pack_size or 1)).quantize(Decimal('0.001'))


def _product_hsn(item):
    product = getattr(item.batch, 'product', None) if getattr(item, 'batch_id', None) else None
    return getattr(product, 'hsn_code', '') if product else ''


def _sale_party(invoice):
    """Customer facts and the tax type of one sale, as billed."""
    outlet = invoice.outlet
    customer = invoice.customer
    name = customer.name.strip() if customer and customer.name and customer.name.strip() else "Cash/Walk-in"
    gstin = customer.gstin.strip().upper() if customer and customer.gstin and customer.gstin.strip() else ""
    home = outlet_state_code(outlet) or "27"
    interstate = bill_is_interstate(invoice)
    pos = home
    if interstate:
        pos = (code_from_state(invoice.place_of_supply) or decide_supply(outlet, customer).party_code or "")
        if pos == home:
            pos = decide_supply(outlet, customer).party_code or ""
    return name, gstin, interstate, pos, home


def _supply_class(is_b2b, interstate, total):
    from apps.gst.conf import B2CL_THRESHOLD
    if is_b2b:
        return "B2B"
    return "B2CL" if interstate and total > Decimal(str(B2CL_THRESHOLD)) else "B2CS"


def _write(outlet, kind, document_id, number, document_date, payload):
    GSTTransactionSnapshot.objects.filter(outlet=outlet, transaction_type=kind, document_id=document_id).delete()
    return GSTTransactionSnapshot.objects.create(
        outlet=outlet,
        gstin=outlet.gstin,
        period=document_date.strftime('%m%Y'),
        transaction_type=kind,
        document_id=document_id,
        document_number=number,
        document_date=document_date,
        snapshot_json=payload,
    )


def create_sale_snapshots(sale_invoice) -> GSTTransactionSnapshot:
    """Creates a GST snapshot for a finalized SaleInvoice."""
    name, gstin, interstate, pos, home = _sale_party(sale_invoice)
    tables = _Tables()

    for item in sale_invoice.items.all():
        taxable = item.taxable_amount or ZERO
        gst = item.gst_amount or ZERO
        stored = (item.igst_amount or ZERO, item.cgst_amount or ZERO, item.sgst_amount or ZERO)
        # the line's own split, unless it does not add up or contradicts the bill (older edits left it stale or zero)
        if abs(sum(stored) - gst) <= Decimal('0.02') and (gst == 0 or (stored[0] > 0) == interstate):
            igst, cgst, sgst = stored
        else:
            igst, cgst, sgst = _split(gst, interstate)
        qty = Decimal(item.qty_strips or 0) + _packs(item.qty_loose or 0, item.pack_size)
        tables.add(item.gst_rate, item.hsn_code or _product_hsn(item), taxable, igst, cgst, sgst, qty)

    if not sale_invoice.items.all():
        header = (sale_invoice.igst_amount or ZERO, sale_invoice.cgst_amount or ZERO, sale_invoice.sgst_amount or ZERO)
        _add_header_only(tables, sale_invoice.taxable_amount, sum(header, ZERO), interstate, split=header)

    payload = {
        'customer_name': name,
        'customer_gstin': gstin,
        'is_b2b': bool(gstin),
        'is_interstate': interstate,
        'pos': pos,
        'supplier_state_code': home,
        'original_supply_classification': _supply_class(bool(gstin), interstate, sale_invoice.grand_total or ZERO),
        **tables.as_json(),
    }
    return _write(sale_invoice.outlet, 'sale', sale_invoice.id, sale_invoice.invoice_no,
                  _get_local_date(sale_invoice.invoice_date), payload)


def create_sales_return_snapshots(sales_return) -> GSTTransactionSnapshot:
    """Creates a GST snapshot for a SalesReturn (credit note): see billing/utils/return_tax.py for what it is worth."""
    from apps.billing.utils.return_tax import return_tax_lines

    outlet = sales_return.outlet
    original = sales_return.original_sale
    if original is not None:
        name, gstin, interstate, pos, home = _sale_party(original)
    else:
        name, gstin, interstate = "Cash/Walk-in", "", False
        pos = home = outlet_state_code(outlet) or "27"

    tables = _Tables()
    for line in return_tax_lines(sales_return):
        item = line['item']
        source = item.original_sale_item
        pack = source.pack_size if source is not None else getattr(item.batch, 'pack_size', 1)
        hsn = (source.hsn_code if source is not None else '') or _product_hsn(item)
        tables.add(line['rate'], hsn, line['taxable'], line['igst'], line['cgst'], line['sgst'],
                   _packs(item.qty_returned, pack))

    manual = bool(getattr(sales_return, 'manual_override', False))
    returned_on = _get_local_date(sales_return.return_date)
    payload = {
        'customer_name': name,
        'customer_gstin': gstin,
        'is_b2b': bool(gstin),
        'is_interstate': interstate,
        'pos': pos,
        'supplier_state_code': home,
        'original_invoice_id': str(original.id) if original else "",
        'original_invoice_no': original.invoice_no if original else "",
        'original_invoice_date': _get_local_date(original.invoice_date).isoformat() if original else None,
        'note_number': sales_return.return_no,
        'note_date': returned_on.isoformat(),
        'reason': sales_return.reason,
        'original_supply_classification': _supply_class(
            bool(gstin), interstate, (original.grand_total if original else sales_return.total_amount) or ZERO),
        'verified_link': not manual,
        'manual_override': manual,
        **tables.as_json(),
    }
    return _write(outlet, 'sales_return', sales_return.id, sales_return.return_no, returned_on, payload)


def _supplier_interstate(outlet, distributor, source_type, document_id):
    """
    The tax type of a purchase document, which stores no split of its own. The supplier's GSTIN settles it; without one,
    what the books recorded (an imported bill booked to IGST stays IGST although its supplier has only a default state).
    A debit note's books can only prove IGST: older entries put every return under CGST / SGST.
    """
    supply = decide_supply(outlet, distributor)
    if supplier_has_gstin(distributor, outlet):
        return supply
    booked = _booked_interstate(outlet, source_type, document_id)
    if booked is None or (source_type == 'RETURN' and booked is False):
        return supply
    home = outlet_state_code(outlet)
    return Supply(booked, ('' if booked else home), supply.party_code)


def _supplier_payload(outlet, distributor, invoice, supply, tables):
    gstin = (distributor.gstin or "").strip().upper()
    return {
        'distributor_name': distributor.name,
        'distributor_gstin': gstin,
        'is_b2b': bool(gstin),
        'is_interstate': supply.interstate,
        'pos': supply.pos,
        'supplier_state_code': outlet_state_code(outlet) or "27",
        'is_import': getattr(invoice, 'is_import', False) if invoice else False,
        'is_rcm': getattr(invoice, 'is_rcm', False) if invoice else False,
        'is_exempt': getattr(invoice, 'is_exempt', False) if invoice else False,
        **tables.as_json(),
    }


def create_purchase_snapshots(purchase_invoice) -> GSTTransactionSnapshot:
    """Creates a GST snapshot for a finalized PurchaseInvoice."""
    outlet = purchase_invoice.outlet
    distributor = purchase_invoice.distributor
    supply = _supplier_interstate(outlet, distributor, 'PURCHASE', purchase_invoice.id)
    items = list(purchase_invoice.items.all())
    taxable_of = taxable_by_line(purchase_invoice, items)

    tables = _Tables()
    for item in items:
        taxable = taxable_of[item.id]
        igst, cgst, sgst = _split(item.gst_amount or ZERO, supply.interstate)
        hsn = item.hsn_code or getattr(item.master_product, 'hsn_code', '') or _product_hsn(item)
        tables.add(item.gst_rate, hsn, taxable, igst, cgst, sgst, Decimal(item.qty or 0), item.cess_amount or ZERO)
    if not items:
        _add_header_only(tables, purchase_invoice.taxable_amount, purchase_invoice.gst_amount, supply.interstate,
                         purchase_invoice.cess_amount)

    return _write(outlet, 'purchase', purchase_invoice.id, purchase_invoice.invoice_no,
                  _get_local_date(purchase_invoice.invoice_date),
                  _supplier_payload(outlet, distributor, purchase_invoice, supply, tables))


def _debit_note_lines(debit_note):
    """
    [(item, GST rate, taxable, GST)]. DebitNoteItem stores qty and the pre-tax rate. When the line rates do not account
    for the note's own GST figure (imported notes carry no rate on their lines at all, so their credit was never
    reversed), that figure is shared over the lines by the products' rates.
    """
    items = list(debit_note.items.all())
    taxable = [(Decimal(i.qty) * Decimal(i.rate)).quantize(CENT) for i in items]
    computed = [(t * Decimal(i.gst_rate) / 100).quantize(CENT) for i, t in zip(items, taxable)]
    booked = debit_note.gst_amount or ZERO
    if booked <= 0 or abs(sum(computed, ZERO) - booked) <= Decimal('1.00'):
        return [(i, Decimal(i.gst_rate), t, g) for i, t, g in zip(items, taxable, computed)]

    rates = [Decimal(getattr(getattr(i.batch, 'product', None), 'gst_rate', 0) or 0) for i in items]
    weights = [t * r for t, r in zip(taxable, rates)]
    if sum(weights, ZERO) <= 0:
        weights = taxable
    total = sum(weights, ZERO)
    lines, given = [], ZERO
    for index, (item, value) in enumerate(zip(items, taxable)):
        share = booked - given if index == len(items) - 1 else (
            (booked * weights[index] / total).quantize(CENT) if total > 0 else ZERO)
        given += share
        rate = rates[index]
        if value > 0 and abs(value * rate / 100 - share) > Decimal('1.00'):
            rate = (share * 100 / value).quantize(CENT)
        lines.append((item, rate, value, share))
    return lines


def create_purchase_return_snapshots(debit_note) -> GSTTransactionSnapshot:
    """Creates a GST snapshot for a finalized DebitNote (Purchase Return)."""
    outlet = debit_note.outlet
    distributor = debit_note.distributor
    supply = _supplier_interstate(outlet, distributor, 'RETURN', debit_note.id)

    tables = _Tables()
    lines = _debit_note_lines(debit_note)
    for item, rate, taxable, gst in lines:
        igst, cgst, sgst = _split(gst, supply.interstate)
        tables.add(rate, _product_hsn(item), taxable, igst, cgst, sgst, Decimal(item.qty))
    if not lines:
        _add_header_only(tables, debit_note.subtotal, debit_note.gst_amount, supply.interstate)

    return _write(outlet, 'purchase_return', debit_note.id, debit_note.debit_note_no,
                  _get_local_date(debit_note.date),
                  _supplier_payload(outlet, distributor, debit_note.purchase_invoice, supply, tables))


# ── keeping the rows complete ────────────────────────────────────────────────

def period_bounds(period):
    """'102026' -> (date(2026, 10, 1), date(2026, 10, 31)); (None, None) when it is not a MMYYYY period."""
    try:
        month, year = int(str(period)[:2]), int(str(period)[2:])
        if len(str(period)) != 6:
            return None, None
        return date(year, month, 1), date(year, month, monthrange(year, month)[1])
    except (TypeError, ValueError):
        return None, None


def _as_date(value):
    if not value:
        return None
    try:
        return _get_local_date(value)
    except (TypeError, ValueError):
        return None


def incomplete_notice(failures) -> str:
    """What to tell the user when documents could not be added to a return ('' when all were)."""
    if not failures:
        return ''
    named = ', '.join(f"{kind.replace('_', ' ')} {number}" for kind, number, _ in failures[:10])
    more = f' and {len(failures) - 10} more' if len(failures) > 10 else ''
    return f'{len(failures)} document(s) could not be included in the GST figures: {named}{more}.'


def ensure_period_snapshots(outlet, period) -> list:
    """`ensure_gst_snapshots` for one MMYYYY return period; nothing for a period that is not one."""
    start, end = period_bounds(period)
    return ensure_gst_snapshots(outlet, start, end) if start else []


def source_documents(outlet, start=None, end=None):
    """(kind, queryset, builder) for every kind of document that belongs in the returns, within the dates."""
    from apps.accounts.models import DebitNote
    from apps.billing.models import SaleInvoice, SalesReturn
    from apps.purchases.models import PurchaseInvoice

    start, end = _as_date(start), _as_date(end)

    def ranged(qs, field, is_datetime=False):
        lookup = f'{field}__date' if is_datetime else field       # whole days: the last day used to be cut at 00:00
        if start:
            qs = qs.filter(**{f'{lookup}__gte': start})
        if end:
            qs = qs.filter(**{f'{lookup}__lte': end})
        return qs

    sales = SaleInvoice.objects.filter(outlet=outlet, is_return=False, is_cancelled=False)
    returns = SalesReturn.objects.filter(outlet=outlet)
    purchases = PurchaseInvoice.objects.filter(
        outlet=outlet, status='POSTED', invoice_date__isnull=False, distributor__isnull=False)
    debit_notes = DebitNote.objects.filter(outlet=outlet)

    return [
        ('sale', ranged(sales, 'invoice_date', True).select_related('outlet', 'customer')
            .prefetch_related('items__batch__product'), create_sale_snapshots),
        ('sales_return', ranged(returns, 'return_date').select_related('outlet', 'original_sale__customer'),
            create_sales_return_snapshots),
        ('purchase', ranged(purchases, 'invoice_date').select_related('outlet', 'distributor')
            .prefetch_related('items__batch__product', 'items__master_product'), create_purchase_snapshots),
        ('purchase_return', ranged(debit_notes, 'date').select_related('outlet', 'distributor', 'purchase_invoice')
            .prefetch_related('items__batch__product'), create_purchase_return_snapshots),
    ]


def lock_outlet_snapshots(outlet):
    """Two reports opened at once must not both add the same row (it would count the document twice)."""
    if connection.vendor == 'postgresql':
        with connection.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', [f'gst-snapshot:{outlet.id}'])


BUILD_CHUNK = 200


def ensure_gst_snapshots(outlet, start=None, end=None, kinds=None) -> list:
    """
    Add the missing rows for the dates (all dates when none are given). One bad document never stops the rest: it is
    logged and returned as (kind, document number, error). A report must show them (`incomplete_notice`): its figures
    leave those documents out.

    Documents are taken BUILD_CHUNK at a time, one transaction each, so opening an old period for the first time does
    not hold every bill of it locked until the last one is done.
    """
    failures = []
    for kind, documents, build in source_documents(outlet, start, end):
        if kinds and kind not in kinds:
            continue
        failed = []
        while True:
            with transaction.atomic():
                lock_outlet_snapshots(outlet)
                have = GSTTransactionSnapshot.objects.filter(outlet=outlet, transaction_type=kind).values('document_id')
                # a document stays locked until its row is committed: a bill cancelled in between waits, and then its
                # save drops the row, instead of the row of the old bill being left behind
                batch = list(documents.exclude(id__in=have).exclude(id__in=failed)
                             .select_for_update(of=('self',))[:BUILD_CHUNK])
                for document in batch:
                    try:
                        with transaction.atomic():
                            build(document)
                    except Exception as exc:  # noqa: BLE001 - reported to the caller and logged
                        logger.exception('GST snapshot failed for %s %s', kind, document.pk)
                        failed.append(document.pk)
                        number = (getattr(document, 'invoice_no', None) or getattr(document, 'return_no', None)
                                  or getattr(document, 'debit_note_no', None) or str(document.pk))
                        failures.append((kind, number, str(exc)))
            if len(batch) < BUILD_CHUNK:
                break
    return failures
