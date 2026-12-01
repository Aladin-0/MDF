"""
Expiry Manager: find near-expiry / expired stock (by date range, month, distributor), export it, and write it off.

One rule for "expired": `expiry_date < today` (a batch expiring TODAY is still sellable), the same as
`batchState()` in the frontend and docs/INVENTORY.md. Do not copy the batch-wise report's `<= today`.

The supplier of a batch is the distributor of its FIRST POSTED purchase (a batch has no distributor column).
`moreSuppliers` is true when other distributors also supplied the same batch number.

Stock is counted in PACKS (strips + loose / the batch's pack size), like the rest of inventory.
"""
import re
from calendar import monthrange
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
from uuid import UUID

from django.db import transaction
from django.db.models import CharField, Count, F, OuterRef, Q, Subquery, UUIDField
from django.db.models.functions import Coalesce

from apps.inventory.models import Batch, ExpiryChallan, ExpiryChallanItem, StockAdjustment
from apps.purchases.models import Distributor, PurchaseItem

DEFAULT_WINDOW_DAYS = 90
MAX_IDS = 5000                      # "select all matching" is refused above this
MAX_REMOVE_ITEMS = 500              # one write-off request
REMOVAL_TYPES = {'EXPIRED': 'Expired', 'DAMAGED': 'Damaged', 'DESTROYED': 'Destroyed'}
UNKNOWN = 'none'                    # the distributor filter value for "no purchase record"


class ExpiryParamError(ValueError):
    pass


class RemovalError(Exception):
    def __init__(self, code, message, batch_id=None):
        super().__init__(message)
        self.code, self.message, self.batch_id = code, message, batch_id


def _money(v):
    return (Decimal(str(v or 0))).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def _date(raw, name):
    try:
        return date.fromisoformat(raw)
    except (TypeError, ValueError):
        raise ExpiryParamError(f'{name} must be a date like 2027-03-31')


@dataclass
class ExpiryFilters:
    ranges: list = field(default_factory=list)       # [(from or None, to or None)], inclusive
    include_expired: bool = False
    distributor_ids: list = field(default_factory=list)
    unknown_distributor: bool = False
    q: str = ''
    sort: str = 'expiry'


def parse_filters(params, today=None) -> ExpiryFilters:
    """From the query string. No date given at all = the next 90 days plus everything already expired."""
    today = today or date.today()
    f = ExpiryFilters()

    for m in [x.strip() for x in (params.get('months') or '').split(',') if x.strip()]:
        if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])', m):
            raise ExpiryParamError('months must look like 2027-03,2027-04')
        y, mo = int(m[:4]), int(m[5:])
        f.ranges.append((date(y, mo, 1), date(y, mo, monthrange(y, mo)[1])))

    start, end = params.get('from'), params.get('to')
    if start or end:
        a = _date(start, 'from') if start else None
        b = _date(end, 'to') if end else None
        if a and b and a > b:
            raise ExpiryParamError('"from" is after "to"')
        f.ranges.append((a, b))

    f.include_expired = str(params.get('includeExpired', '')).lower() in ('1', 'true', 'yes')
    if not f.ranges:
        f.ranges = [(today, today + timedelta(days=DEFAULT_WINDOW_DAYS))]
        f.include_expired = True

    for d in [x.strip() for x in (params.get('distributorIds') or '').split(',') if x.strip()]:
        if d == UNKNOWN:
            f.unknown_distributor = True
            continue
        try:
            f.distributor_ids.append(str(UUID(d)))
        except ValueError:
            raise ExpiryParamError('distributorIds must be ids (or "none")')

    f.q = (params.get('q') or '').strip()[:100]
    sort = params.get('sort') or 'expiry'
    f.sort = sort if sort in ('expiry', 'distributor', 'product', 'value') else 'expiry'
    return f


def _first_posted_purchase():
    return (PurchaseItem.objects
            .filter(batch=OuterRef('pk'), invoice__status='POSTED', invoice__distributor__isnull=False)
            .order_by('invoice__invoice_date', 'created_at'))


def annotated_batches(outlet):
    """Every active batch of the outlet that still holds stock, with its first supplier."""
    first = _first_posted_purchase()
    suppliers = (PurchaseItem.objects.filter(batch=OuterRef('pk'), invoice__status='POSTED', invoice__distributor__isnull=False)
                 .order_by().values('batch').annotate(c=Count('invoice__distributor_id', distinct=True)).values('c'))
    return (Batch.objects.filter(outlet=outlet, is_active=True).filter(Q(qty_strips__gt=0) | Q(qty_loose__gt=0))
            .select_related('product')
            .annotate(dist_id=Coalesce(Subquery(first.values('invoice__distributor_id')[:1]), F('supplier_id'), output_field=UUIDField()),       # a posted purchase wins; else the supplier assigned to the batch
                      dist_name=Coalesce(Subquery(first.values('invoice__distributor__name')[:1]), F('supplier__name'), output_field=CharField()),
                      inv_id=Subquery(first.values('invoice_id')[:1]),
                      inv_no=Subquery(first.values('invoice__invoice_no')[:1]),
                      dist_count=Subquery(suppliers[:1])))


def expiry_queryset(outlet, f: ExpiryFilters, today=None):
    """Those batches inside the window, narrowed by distributor and search."""
    today = today or date.today()
    window = Q()
    for a, b in f.ranges:
        part = Q()
        if a:
            part &= Q(expiry_date__gte=a)
        if b:
            part &= Q(expiry_date__lte=b)
        window |= part
    if f.include_expired:
        window |= Q(expiry_date__lt=today)

    qs = annotated_batches(outlet).filter(window)
    if f.distributor_ids or f.unknown_distributor:
        dq = Q(dist_id__in=f.distributor_ids) if f.distributor_ids else Q()
        if f.unknown_distributor:
            dq |= Q(dist_id__isnull=True)
        qs = qs.filter(dq)
    if f.q:
        qs = qs.filter(Q(product__name__icontains=f.q) | Q(batch_no__icontains=f.q))
    return qs


def packs_of(b) -> Decimal:
    size = b.pack_size or 1
    return Decimal(b.qty_strips or 0) + Decimal(b.qty_loose or 0) / Decimal(size)


def row_of(b, today, show_rates: bool) -> dict:
    packs = packs_of(b)
    cost_rate = b.landing_rate if b.landing_rate is not None else b.purchase_rate   # the project's cost value is at landing
    row = {
        'id': str(b.id),
        'productId': str(b.product_id) if b.product_id else None,
        'productName': b.product.name if b.product else 'Custom product',
        'manufacturer': b.product.manufacturer if b.product else '',
        'batchNo': b.batch_no,
        'expiryDate': b.expiry_date.isoformat(),
        'daysToExpiry': (b.expiry_date - today).days,
        'qtyStrips': b.qty_strips, 'qtyLoose': b.qty_loose,
        'packSize': b.pack_size or 1, 'packType': b.pack_type, 'packUnit': b.pack_unit,
        'packs': float(round(packs, 3)),
        'mrp': float(b.mrp),
        'mrpValue': float(_money(packs * b.mrp)),
        'rackLocation': b.rack_location or '',
        'distributorId': str(b.dist_id) if b.dist_id else None,
        'distributorName': b.dist_name or '',
        'moreSuppliers': (b.dist_count or 0) > 1,
        'supplierAssigned': bool(b.dist_id and not b.inv_id),         # known from an assignment, not from a purchase invoice
        'purchaseInvoiceId': str(b.inv_id) if b.inv_id else None,     # the invoice a debit note (return) is made against
        'purchaseInvoiceNo': b.inv_no or '',
    }
    if show_rates:
        row['purchaseRate'] = float(b.purchase_rate)
        row['landingRate'] = float(b.landing_rate) if b.landing_rate is not None else None
        row['costValue'] = float(_money(packs * cost_rate))
    return row


_SORTS = {
    'expiry': lambda r: (r['expiryDate'], r['productName'].lower()),
    'distributor': lambda r: (r['distributorName'] == '', r['distributorName'].lower(), r['expiryDate']),
    'product': lambda r: (r['productName'].lower(), r['expiryDate']),
}


def summarize(rows, show_rates: bool):
    """Totals and per-distributor groups over EVERY matching row (not just the page on screen)."""
    totals = {
        'batches': len(rows),
        'products': len({r['productId'] or r['productName'] for r in rows}),
        'expiredBatches': sum(1 for r in rows if r['daysToExpiry'] < 0),
        'mrpValue': float(_money(sum(Decimal(str(r['mrpValue'])) for r in rows))),
    }
    groups = {}
    for r in rows:
        g = groups.setdefault(r['distributorId'], {'distributorId': r['distributorId'], 'name': r['distributorName'] or 'No purchase record',
                                                   'batches': 0, 'mrpValue': Decimal('0'), 'costValue': Decimal('0')})
        g['batches'] += 1
        g['mrpValue'] += Decimal(str(r['mrpValue']))
        if show_rates:
            g['costValue'] += Decimal(str(r['costValue']))
    out = []
    for g in groups.values():
        item = {'distributorId': g['distributorId'], 'name': g['name'], 'batches': g['batches'], 'mrpValue': float(_money(g['mrpValue']))}
        if show_rates:
            item['costValue'] = float(_money(g['costValue']))
        out.append(item)
    out.sort(key=lambda g: (g['distributorId'] is None, g['name'].lower()))
    totals['distributors'] = sum(1 for g in out if g['distributorId'])
    if show_rates:
        totals['costValue'] = float(_money(sum(Decimal(str(r['costValue'])) for r in rows)))
    return totals, out


def sort_rows(rows, sort):
    if sort == 'value':
        rows.sort(key=lambda r: -(r.get('costValue', r['mrpValue'])))
    else:
        rows.sort(key=_SORTS[sort])
    return rows


def build_rows(outlet, f: ExpiryFilters, show_rates: bool, today=None):
    today = today or date.today()
    rows = [row_of(b, today, show_rates) for b in expiry_queryset(outlet, f, today)]
    return sort_rows(rows, f.sort)


# ───────────────────────────── write-off ─────────────────────────────

def confirms_identity(user, secret) -> bool:
    """
    Is `secret` the signed-in user's own password (or their staff PIN: the login box takes either, so this one does too)?
    Used to confirm a write-off by the person who is actually signed in, not by "any staff PIN of the outlet".
    """
    from django.contrib.auth.hashers import check_password
    if user.check_password(secret):
        return True
    return bool(getattr(user, 'staff_pin', '')) and check_password(secret, user.staff_pin)


def _count(v, name, batch_id):
    if v is None or v == '':
        return None
    if isinstance(v, bool) or not isinstance(v, int) or v < 0:
        raise RemovalError('BAD_QTY', f'{name} must be a whole number, 0 or more', batch_id)
    return v


@transaction.atomic
def remove_stock_bulk(*, outlet, items, adjustment_type, reason, staff, actor):
    """
    Write stock off for many batches in ONE transaction: if any batch cannot be written off, NOTHING is.

    items: [{batchId, qtyStrips?, qtyLoose?}]; no quantity at all = everything the batch holds.
    Raises RemovalError (the transaction rolls back). Returns one dict per batch.
    """
    from apps.audit import recorder
    from apps.inventory.ledger_health import open_if_missing
    from apps.inventory.services import post_stock_ledger_entry

    if adjustment_type not in REMOVAL_TYPES:
        raise RemovalError('BAD_TYPE', 'type must be EXPIRED, DAMAGED or DESTROYED')
    if not items:
        raise RemovalError('NO_ITEMS', 'Choose at least one batch')
    if len(items) > MAX_REMOVE_ITEMS:
        raise RemovalError('TOO_MANY', f'At most {MAX_REMOVE_ITEMS} batches at a time')

    wanted = {}
    for it in items:
        try:
            bid = str(UUID(str(it.get('batchId'))))
        except (ValueError, AttributeError):
            raise RemovalError('BAD_BATCH', 'A batch id is missing or invalid')
        if bid in wanted:
            raise RemovalError('DUPLICATE', 'The same batch is listed twice', bid)
        wanted[bid] = it

    # lock in a fixed order (two people removing overlapping batches cannot deadlock); `of=self`: Postgres refuses
    # FOR UPDATE on the nullable product join. The outlet filter means an id from another outlet is simply "not found".
    locked = {str(b.id): b for b in Batch.objects.select_for_update(of=('self',)).select_related('product')
              .filter(id__in=list(wanted), outlet=outlet).order_by('id')}
    for bid in wanted:
        if bid not in locked:
            raise RemovalError('NOT_FOUND', 'A batch was not found in this outlet', bid)

    today = date.today()
    label = REMOVAL_TYPES[adjustment_type]
    note = (reason or '').strip()
    done = []
    for bid, it in wanted.items():
        b = locked[bid]
        size = b.pack_size or 1
        held = (b.qty_strips or 0) * size + (b.qty_loose or 0)
        rs, rl = _count(it.get('qtyStrips'), 'qtyStrips', bid), _count(it.get('qtyLoose'), 'qtyLoose', bid)
        take = held if rs is None and rl is None else (rs or 0) * size + (rl or 0)
        name = f"{b.product.name if b.product else 'Custom product'} {b.batch_no}"
        if take <= 0:
            raise RemovalError('NOTHING_TO_REMOVE', f'{name}: nothing to remove', bid)
        if take > held:
            raise RemovalError('INSUFFICIENT', f'{name}: only {held} unit(s) in stock, cannot remove {take}', bid)

        old = {'qty_strips': b.qty_strips, 'qty_loose': b.qty_loose}
        left = held - take
        b.qty_strips, b.qty_loose = left // size, left % size
        b.save(update_fields=['qty_strips', 'qty_loose'])

        packs_out = Decimal(take) / Decimal(size)
        # a batch with no ledger history would otherwise start from zero and show a NEGATIVE balance after this write-off
        open_if_missing(outlet, b, Decimal(held) / Decimal(size), actor)
        post_stock_ledger_entry(
            outlet=outlet, product=b.product, batch=b, txn_type='ADJUSTMENT_OUT', txn_date=today,
            voucher_type='Stock Adjustment', voucher_number='ADJ',
            party_name=f'{label} – {note or "Expiry write-off"}',
            qty_in=0, qty_out=packs_out, rate=b.purchase_rate, source_object=b, actor=actor,
            adjustment_type=adjustment_type, adjustment_reason=note or None,
        )
        cost_rate = b.landing_rate if b.landing_rate is not None else b.purchase_rate
        done.append({
            'batchId': bid, 'batchNo': b.batch_no, 'productName': b.product.name if b.product else 'Custom product',
            'removedUnits': take, 'removedPacks': float(round(packs_out, 3)),
            'costValue': float(_money(packs_out * cost_rate)),
        })
        done[-1]['_expired'] = b.expiry_date < today
        done[-1]['_before'] = {'strips': old['qty_strips'], 'loose': old['qty_loose']}
        done[-1]['_batch'] = b
        done[-1]['_take'] = take
        done[-1]['_packs'] = packs_out
    # Save permanent ExpiryChallan snapshot (retained 1+ year)
    challan = _record_challan(
        outlet=outlet,
        removed=done,
        kind=ExpiryChallan.KIND_WRITEOFF,
        adjustment_type=adjustment_type,
        distributor=None,
        notes=note,
        actor=actor,
        challan_date=today,
    )
    # ONE event for the whole removal (not one per batch): who, how many, how much, how many had not expired. The rules read the metadata.
    total_cost = sum(d['costValue'] for d in done)
    not_expired = sum(1 for d in done if not d['_expired'])
    recorder.safe_record(
        'stock.bulk_written_off', actor=actor, outlet=outlet, module='inventory', action='ADJUST', entity_type='Batch',
        entity_label=f"{len(done)} batch{'es' if len(done) != 1 else ''}", amount=total_cost, reason=f'{label}: {note}' if note else label,
        reason_code=adjustment_type, ctx={'count': len(done), 'challanNo': challan.challan_no},
        changes=[{'field': d['batchNo'], 'label': f"{d['productName']} · batch {d['batchNo']}", 'before': 'In stock', 'after': f"{d['removedUnits']} unit(s) removed"} for d in done[:200]],
        metadata={'count': len(done), 'value': total_cost, 'not_expired': not_expired, 'kind': adjustment_type, 'challanNo': challan.challan_no,
                  'items': [{'batchId': d['batchId'], 'batchNo': d['batchNo'], 'product': d['productName'], 'units': d['removedUnits'], 'value': d['costValue'], 'expired': d['_expired']} for d in done[:200]]},
    )
    for d in done:
        d.pop('_expired', None)
        d.pop('_before', None)
        d.pop('_batch', None)
        d.pop('_take', None)
        d.pop('_packs', None)
    return done


# ───────────────────────────── Excel ─────────────────────────────

def build_workbook(rows, totals, groups, show_rates: bool, outlet_name: str, subtitle: str) -> bytes:
    import openpyxl
    from openpyxl.styles import Alignment
    from apps.inventory import xlsx_helpers as xh

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Near expiry'
    xh.title_block(ws, f'Near-expiry stock · {outlet_name}', subtitle)

    cols = ['Distributor', 'Product', 'Manufacturer', 'Batch', 'Expiry', 'Days left', 'Strips', 'Loose', 'Pack size', 'Packs', 'MRP']
    widths = [26, 32, 28, 14, 13, 9, 8, 8, 9, 9, 10]
    if show_rates:
        cols += ['Purchase rate', 'Landing rate', 'Cost value']
        widths += [13, 13, 14]
    cols += ['MRP value', 'Rack']
    widths += [14, 12]
    ncols = len(cols)
    idx = {name: i for i, name in enumerate(cols, start=1)}
    xh.header(ws, 4, cols, widths, right={idx[c] for c in ('Days left', 'Strips', 'Loose', 'Pack size', 'Packs', 'MRP', 'MRP value', 'Purchase rate', 'Landing rate', 'Cost value') if c in idx})

    for r in rows:
        line = [xh.safe(r['distributorName'] or 'No purchase record') + ('' if not r['moreSuppliers'] else ' (+ more)'), xh.safe(r['productName']),
                xh.safe(r['manufacturer']), xh.safe(r['batchNo']), date.fromisoformat(r['expiryDate']), r['daysToExpiry'],
                r['qtyStrips'], r['qtyLoose'], r['packSize'], r['packs'], r['mrp']]
        if show_rates:
            line += [r['purchaseRate'], r['landingRate'] if r['landingRate'] is not None else '', r['costValue']]
        line += [r['mrpValue'], xh.safe(r['rackLocation'])]
        ws.append(line)
    last = ws.max_row
    money = {idx[c]: xh.MONEY for c in ('MRP', 'MRP value', 'Purchase rate', 'Landing rate', 'Cost value') if c in idx}
    xh.style_cells(ws, 5, last, {idx['Expiry']: xh.DATE, idx['Days left']: xh.INT, idx['Packs']: xh.PACKS, **money},
                   right={idx[c] for c in ('Days left', 'Strips', 'Loose', 'Pack size', 'Packs', 'MRP', 'MRP value', 'Purchase rate', 'Landing rate', 'Cost value') if c in idx})
    for n, r in enumerate(rows, start=5):
        if r['daysToExpiry'] < 0:
            ws.cell(row=n, column=idx['Days left']).font = xh.RED          # expired: red AND a negative number of days

    total = ['Total', f"{totals['batches']} batches"] + [''] * (ncols - 2)
    total[idx['MRP value'] - 1] = totals['mrpValue']
    if show_rates:
        total[idx['Cost value'] - 1] = totals['costValue']
    ws.append(total)
    xh.total_row(ws, ws.max_row, ncols)
    for name in ('MRP value', 'Cost value'):
        if name in idx:
            ws.cell(row=ws.max_row, column=idx[name]).number_format = xh.MONEY
            ws.cell(row=ws.max_row, column=idx[name]).alignment = Alignment(horizontal='right')
    xh.finish(ws, 4, last, ncols, freeze_cols=2)

    s2 = wb.create_sheet('By distributor')
    heads = ['Distributor', 'Batches', 'MRP value'] + (['Cost value'] if show_rates else [])
    xh.header(s2, 1, heads, [34, 10, 16, 16], right={2, 3, 4})
    for g in groups:
        s2.append([xh.safe(g['name']), g['batches'], g['mrpValue']] + ([g['costValue']] if show_rates else []))
    xh.style_cells(s2, 2, s2.max_row, {2: xh.INT, 3: xh.MONEY, 4: xh.MONEY}, right={2, 3, 4})
    xh.finish(s2, 1, s2.max_row, len(heads), landscape=False)

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ───────────────────────────── Expiry Challans & 1-Year Archive ─────────────────────────────

def _first_purchase_map(batch_ids) -> dict:
    """First posted PurchaseItem per batch (1 query) for bill no, date, rate, discount, and GST."""
    out = {}
    if not batch_ids:
        return out
    qs = (PurchaseItem.objects
          .filter(batch_id__in=batch_ids, invoice__status='POSTED')
          .select_related('invoice', 'invoice__distributor')
          .order_by('batch_id', 'invoice__invoice_date', 'created_at'))
    for pi in qs:
        if pi.batch_id not in out:
            out[pi.batch_id] = pi
    return out


def _next_challan_no(outlet, challan_date: date) -> str:
    prefix = f"EXP-{challan_date.strftime('%Y%m%d')}-"
    last = (ExpiryChallan.objects.select_for_update()
            .filter(outlet=outlet, challan_no__startswith=prefix)
            .order_by('-challan_no').values_list('challan_no', flat=True).first())
    seq = 1
    if last:
        try:
            seq = int(last[len(prefix):]) + 1
        except ValueError:
            seq = ExpiryChallan.objects.filter(outlet=outlet, challan_no__startswith=prefix).count() + 1
    return f'{prefix}{seq:03d}'


def _dist_address(d: Distributor) -> str:
    return ', '.join(x for x in [d.address, d.city, d.state] if x and str(x).strip())


def _record_challan(outlet, removed: list, kind: str, adjustment_type: str, distributor, notes: str, actor, challan_date: date) -> ExpiryChallan:
    """Persist an ExpiryChallan and frozen ExpiryChallanItem snapshots inside the caller's transaction."""
    pi_map = _first_purchase_map([d['_batch'].id for d in removed])
    interstate = bool(distributor and outlet.state_code and distributor.state_code and outlet.state_code != distributor.state_code)
    challan = ExpiryChallan.objects.create(
        outlet=outlet,
        challan_no=_next_challan_no(outlet, challan_date),
        kind=kind,
        adjustment_type=adjustment_type,
        challan_date=challan_date,
        distributor=distributor,
        distributor_name=distributor.name if distributor else '',
        distributor_address=_dist_address(distributor) if distributor else '',
        distributor_phone=(distributor.phone or distributor.mobile or '') if distributor else '',
        distributor_gstin=(distributor.gstin or '') if distributor else '',
        distributor_dl_no=(distributor.drug_license_no or '') if distributor else '',
        notes=notes,
        created_by=actor if getattr(actor, 'is_authenticated', False) else None,
    )
    items = []
    subtotal = cgst_total = sgst_total = igst_total = disc_total = Decimal('0.00')
    for d in removed:
        b = d['_batch']
        pi = pi_map.get(b.id)
        size = b.pack_size or 1
        take = d['_take']
        packs = d['_packs']
        rate = Decimal(str(pi.rate if pi and pi.rate else (b.landing_rate if b.landing_rate is not None else b.purchase_rate) or 0))
        disc_pct = Decimal(str(pi.discount_pct if pi else 0))
        gst_rate = Decimal(str((pi.gst_rate if pi and pi.gst_rate is not None else (b.product.gst_rate if b.product else 0)) or 0))
        gross = _money(packs * rate)
        disc_amt = _money(gross * disc_pct / Decimal('100'))
        taxable = gross - disc_amt
        tax_amt = _money(taxable * gst_rate / Decimal('100'))
        if interstate:
            cgst = sgst = Decimal('0.00')
            igst = tax_amt
        else:
            cgst = _money(tax_amt / Decimal('2'))
            sgst = tax_amt - cgst
            igst = Decimal('0.00')
        line_total = taxable + cgst + sgst + igst
        subtotal += taxable
        disc_total += disc_amt
        cgst_total += cgst
        sgst_total += sgst
        igst_total += igst
        pack_label = f'{size}{b.pack_unit or ""}'.strip() if size > 1 or b.pack_unit else (b.pack_type or '')
        items.append(ExpiryChallanItem(
            challan=challan,
            batch=b,
            product_name=b.product.name if b.product else 'Custom product',
            mfg_name=(b.product.manufacturer if b.product and b.product.manufacturer else ''),
            pack_label=pack_label[:50],
            hsn_code=(b.product.hsn_code if b.product and b.product.hsn_code else ''),
            batch_no=b.batch_no,
            expiry_date=b.expiry_date,
            source_bill_no=pi.invoice.invoice_no if pi else '',
            source_bill_date=pi.invoice.invoice_date if pi else None,
            qty_strips=take // size,
            qty_loose=take % size,
            pack_size=size,
            free_qty=0,
            packs=packs.quantize(Decimal('0.001'), rounding=ROUND_HALF_UP),
            mrp=b.mrp,
            rate=rate.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP),
            discount_pct=disc_pct.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP),
            gst_rate=gst_rate.quantize(Decimal('0.01'), rounding=ROUND_HALF_UP),
            taxable_amount=taxable,
            cgst_amount=cgst,
            sgst_amount=sgst,
            igst_amount=igst,
            line_total=line_total,
        ))
    ExpiryChallanItem.objects.bulk_create(items)
    exact_total = subtotal + cgst_total + sgst_total + igst_total
    rounded_total = exact_total.quantize(Decimal('1'), rounding=ROUND_HALF_UP)
    challan.subtotal = subtotal
    challan.discount_amount = disc_total
    challan.cgst_amount = cgst_total
    challan.sgst_amount = sgst_total
    challan.igst_amount = igst_total
    challan.round_off = rounded_total - exact_total
    challan.grand_total = rounded_total
    challan.save(update_fields=['subtotal', 'discount_amount', 'cgst_amount', 'sgst_amount', 'igst_amount', 'round_off', 'grand_total'])
    return challan


@transaction.atomic
def create_return_challan(*, outlet, items: list, distributor_id=None, notes: str = '', staff=None, actor=None) -> ExpiryChallan:
    """
    Create a Marg-style Expiry Return Challan (can span multiple purchase bills for the same distributor),
    write off the stock atomically, and preserve the frozen snapshot for 1+ year.
    """
    if not items or len(items) > MAX_REMOVE_ITEMS:
        raise RemovalError('BAD_ITEMS', f'Send between 1 and {MAX_REMOVE_ITEMS} batches.')
    distributor = None
    if distributor_id:
        distributor = Distributor.objects.filter(id=distributor_id, outlet=outlet).first()
        if not distributor:
            raise RemovalError('BAD_DISTRIBUTOR', 'Distributor not found in this outlet.')

    wanted = {}
    for it in items:
        if not isinstance(it, dict):
            raise RemovalError('BAD_ITEM', 'Each item must be an object')
        try:
            bid = str(UUID(str(it.get('batchId') or '')))
        except ValueError:
            raise RemovalError('BAD_BATCH', 'A batch id is missing or invalid')
        if bid in wanted:
            raise RemovalError('DUPLICATE', 'The same batch is listed twice', bid)
        wanted[bid] = it

    locked = {str(b.id): b for b in Batch.objects.select_for_update(of=('self',)).select_related('product')
              .filter(id__in=list(wanted), outlet=outlet).order_by('id')}
    for bid in wanted:
        if bid not in locked:
            raise RemovalError('NOT_FOUND', 'A batch was not found in this outlet', bid)

    from apps.inventory.ledger_health import open_if_missing
    from apps.inventory.services import post_stock_ledger_entry
    today = date.today()
    note = (notes or '').strip()
    removed = []
    for bid, it in wanted.items():
        b = locked[bid]
        size = b.pack_size or 1
        held = (b.qty_strips or 0) * size + (b.qty_loose or 0)
        rs, rl = _count(it.get('qtyStrips'), 'qtyStrips', bid), _count(it.get('qtyLoose'), 'qtyLoose', bid)
        take = held if rs is None and rl is None else (rs or 0) * size + (rl or 0)
        if take <= 0:
            raise RemovalError('NOTHING_TO_REMOVE', f'{b.batch_no}: nothing to remove', bid)
        if take > held:
            raise RemovalError('INSUFFICIENT', f'{b.batch_no}: only {held} unit(s) in stock, cannot remove {take}', bid)
        left = held - take
        b.qty_strips, b.qty_loose = left // size, left % size
        b.save(update_fields=['qty_strips', 'qty_loose'])
        packs_out = Decimal(take) / Decimal(size)
        open_if_missing(outlet, b, Decimal(held) / Decimal(size), actor)
        post_stock_ledger_entry(
            outlet=outlet, product=b.product, batch=b, txn_type='ADJUSTMENT_OUT', txn_date=today,
            voucher_type='Expiry Challan', voucher_number='EXP',
            party_name=distributor.name if distributor else (note or 'Expiry return'),
            qty_in=0, qty_out=packs_out, rate=b.purchase_rate, source_object=b, actor=actor,
            adjustment_type='EXPIRED', adjustment_reason=note or 'Expiry return challan',
        )
        cost_rate = b.landing_rate if b.landing_rate is not None else b.purchase_rate
        removed.append({
            'batchId': bid, 'batchNo': b.batch_no, 'productName': b.product.name if b.product else 'Custom product',
            'removedUnits': take, 'costValue': float(_money(packs_out * cost_rate)),
            '_batch': b, '_take': take, '_packs': packs_out,
        })

    return _record_challan(
        outlet=outlet, removed=removed, kind=ExpiryChallan.KIND_RETURN,
        adjustment_type='EXPIRED', distributor=distributor, notes=note, actor=actor, challan_date=today,
    )


def list_challans(outlet, params, show_rates: bool) -> dict:
    """List ExpiryChallan records; defaults to the last 365 days (1 year) unless `from` is given."""
    today = date.today()
    start = _date(params.get('from'), 'from') if params.get('from') else (today - timedelta(days=365))
    end = _date(params.get('to'), 'to') if params.get('to') else today
    qs = ExpiryChallan.objects.filter(outlet=outlet, challan_date__gte=start, challan_date__lte=end).prefetch_related('items')
    kind = (params.get('kind') or '').upper()
    if kind in (ExpiryChallan.KIND_RETURN, ExpiryChallan.KIND_WRITEOFF):
        qs = qs.filter(kind=kind)
    dist_id = params.get('distributorId')
    if dist_id:
        try:
            qs = qs.filter(distributor_id=str(UUID(str(dist_id))))
        except ValueError:
            raise ExpiryParamError('distributorId must be a valid id')
    q = (params.get('q') or '').strip()[:100]
    if q:
        qs = qs.filter(
            Q(challan_no__icontains=q) | Q(distributor_name__icontains=q)
            | Q(items__product_name__icontains=q) | Q(items__batch_no__icontains=q)
            | Q(items__source_bill_no__icontains=q)
        ).distinct()

    rows = []
    for c in qs:
        items = list(c.items.all())
        row = {
            'id': str(c.id),
            'challanNo': c.challan_no,
            'kind': c.kind,
            'adjustmentType': c.adjustment_type,
            'challanDate': c.challan_date.isoformat(),
            'distributorId': str(c.distributor_id) if c.distributor_id else None,
            'distributorName': c.distributor_name or 'Write-off (No distributor)',
            'itemCount': len(items),
            'totalPacks': float(sum((it.packs for it in items), Decimal('0'))),
            'notes': c.notes,
            'createdAt': c.created_at.isoformat(),
        }
        if show_rates:
            row['subtotal'] = float(c.subtotal)
            row['gstAmount'] = float(c.cgst_amount + c.sgst_amount + c.igst_amount)
            row['grandTotal'] = float(c.grand_total)
        rows.append(row)
    return {'data': rows, 'from': start.isoformat(), 'to': end.isoformat()}


def challan_detail(outlet, challan_id, show_rates: bool) -> dict | None:
    """Full Marg-style Expiry Challan payload including outlet, distributor, items, and GST slab table."""
    c = ExpiryChallan.objects.filter(id=challan_id, outlet=outlet).prefetch_related('items').first()
    if not c:
        return None
    items_out = []
    slabs = {s: {'rate': float(s), 'taxable': Decimal('0.00'), 'discount': Decimal('0.00'), 'sgst': Decimal('0.00'), 'cgst': Decimal('0.00'), 'igst': Decimal('0.00'), 'totalGst': Decimal('0.00')} for s in (Decimal('0.00'), Decimal('5.00'), Decimal('12.00'), Decimal('18.00'), Decimal('28.00'))}
    for idx, it in enumerate(c.items.all(), start=1):
        r = it.gst_rate.quantize(Decimal('0.01'))
        if r not in slabs:
            slabs[r] = {'rate': float(r), 'taxable': Decimal('0.00'), 'discount': Decimal('0.00'), 'sgst': Decimal('0.00'), 'cgst': Decimal('0.00'), 'igst': Decimal('0.00'), 'totalGst': Decimal('0.00')}
        slabs[r]['taxable'] += it.taxable_amount
        slabs[r]['sgst'] += it.sgst_amount
        slabs[r]['cgst'] += it.cgst_amount
        slabs[r]['igst'] += it.igst_amount
        slabs[r]['totalGst'] += it.sgst_amount + it.cgst_amount + it.igst_amount
        item_row = {
            'sn': idx,
            'id': str(it.id),
            'productName': it.product_name,
            'mfgName': it.mfg_name,
            'packLabel': it.pack_label,
            'hsnCode': it.hsn_code,
            'batchNo': it.batch_no,
            'expiryDate': it.expiry_date.isoformat(),
            'sourceBillNo': it.source_bill_no,
            'sourceBillDate': it.source_bill_date.isoformat() if it.source_bill_date else None,
            'qtyStrips': it.qty_strips,
            'qtyLoose': it.qty_loose,
            'packSize': it.pack_size,
            'freeQty': it.free_qty,
            'packs': float(it.packs),
            'mrp': float(it.mrp),
        }
        if show_rates:
            item_row.update({
                'rate': float(it.rate),
                'discountPct': float(it.discount_pct),
                'gstRate': float(it.gst_rate),
                'sgstPct': float(it.gst_rate / 2) if it.igst_amount == 0 else 0.0,
                'cgstPct': float(it.gst_rate / 2) if it.igst_amount == 0 else 0.0,
                'igstPct': float(it.gst_rate) if it.igst_amount > 0 else 0.0,
                'taxableAmount': float(it.taxable_amount),
                'cgstAmount': float(it.cgst_amount),
                'sgstAmount': float(it.sgst_amount),
                'igstAmount': float(it.igst_amount),
                'lineTotal': float(it.line_total),
            })
        items_out.append(item_row)

    out = {
        'id': str(c.id),
        'challanNo': c.challan_no,
        'kind': c.kind,
        'adjustmentType': c.adjustment_type,
        'challanDate': c.challan_date.isoformat(),
        'notes': c.notes,
        'outlet': {
            'name': outlet.name,
            'address': ', '.join(x for x in [outlet.address, outlet.city, outlet.state, outlet.pincode] if x),
            'phone': outlet.phone,
            'gstin': outlet.gstin,
            'drugLicenseNo': outlet.drug_license_no,
        },
        'distributor': {
            'id': str(c.distributor_id) if c.distributor_id else None,
            'name': c.distributor_name or 'Write-off (No distributor)',
            'address': c.distributor_address,
            'phone': c.distributor_phone,
            'gstin': c.distributor_gstin,
            'drugLicenseNo': c.distributor_dl_no,
        },
        'items': items_out,
    }
    if show_rates:
        out['totals'] = {
            'subtotal': float(c.subtotal),
            'discountAmount': float(c.discount_amount),
            'cgstAmount': float(c.cgst_amount),
            'sgstAmount': float(c.sgst_amount),
            'igstAmount': float(c.igst_amount),
            'roundOff': float(c.round_off),
            'grandTotal': float(c.grand_total),
        }
        out['gstSlabs'] = [
            {
                'rate': s['rate'],
                'taxable': float(s['taxable']),
                'discount': float(s['discount']),
                'sgst': float(s['sgst']),
                'cgst': float(s['cgst']),
                'igst': float(s['igst']),
                'totalGst': float(s['totalGst']),
            }
            for s in sorted(slabs.values(), key=lambda x: x['rate'])
        ]
    return out
