"""
Settings -> Import from Marg -> "Update stock": bring Marg's stock report into an outlet that already works in MediFlow,
WITHOUT deleting anything.

Every batch of the stock report is compared with the outlet's batches and gets one kind:

    same           both have it with the same quantity                  -> nothing to do
    different      both have it, the quantities differ                  -> default: keep MediFlow's
    new            only Marg has it                                     -> default: add it
    lookalike      only Marg has it, but a MediFlow batch looks the same -> the user must say same / different
    only_mediflow  only MediFlow has it (with stock)                    -> default: keep

The user changes the defaults (row by row, or with a quick button). Nothing is written until "Update stock" is confirmed;
then every change is ONE stock-ledger row (ADJUSTMENT_IN / ADJUSTMENT_OUT, voucher "Update from Marg", no GST write-off:
a count correction is not a loss of goods), product details are never edited (a product Marg has and MediFlow does not
is created), and it is refused when a batch being changed was sold or edited since the check (its numbers moved).

Quantities are compared in UNITS (tablets, pieces): Marg's pack and a MediFlow batch's pack may differ in size.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal

from django.db import transaction

from apps.inventory import pack_rules
from apps.inventory.models import Batch, MasterProduct

from . import plan as P
from . import rules
from .apply import ImportRefused
from .books import HISTORY_BATCH

UPDATE_VOUCHER = 'Update from Marg'
SAME, DIFFERENT, NEW, LOOKALIKE, ONLY_MEDIFLOW = 'same', 'different', 'new', 'lookalike', 'only_mediflow'
KINDS = (DIFFERENT, NEW, LOOKALIKE, ONLY_MEDIFLOW, SAME)
# what a row can be set to
KEEP, MARG, OWN, ADD, SKIP, ZERO, SAME_KEEP, SAME_MARG = 'keep', 'marg', 'own', 'add', 'skip', 'zero', 'same_keep', 'same_marg'
ALLOWED = {
    SAME: {KEEP},
    DIFFERENT: {KEEP, MARG, OWN},
    NEW: {ADD, SKIP, OWN},
    LOOKALIKE: {SAME_KEEP, SAME_MARG, ADD},
    ONLY_MEDIFLOW: {KEEP, ZERO, OWN},
}
BULK = ('keep', 'marg', 'marg_if_zero')     # quick buttons for the "different" rows
BULK_NEEDS = ('keep', 'same_marg', 'add')   # quick buttons for undecided "Needs your choice" rows
ZERO_D = Decimal('0')
MAX_UNITS = 10_000_000


def norm_batch(text) -> str:
    return ' '.join((text or rules.NO_BATCH)[:100].upper().split())


def alnum(text) -> str:
    return ''.join(ch for ch in (text or '').upper() if ch.isalnum())


def units_of(strips, loose, size) -> int:
    return int(strips or 0) * max(int(size or 1), 1) + int(loose or 0)


def _rates(mrp, purchase, landing, size) -> dict:
    """Per-UNIT rates (a pack's rate / its size), so units of any pack can be valued."""
    size = Decimal(max(int(size or 1), 1))
    cost = Decimal(landing or purchase or 0)
    return {'cost': float(cost / size), 'mrp': float(Decimal(mrp or 0) / size)}


def _pack(size, unit, ptype) -> dict:
    return {'size': max(int(size or 1), 1), 'unit': unit or '', 'type': ptype or '',
            'loose': pack_rules.allows_loose(max(int(size or 1), 1), ptype or '')}


def compare(outlet, plan) -> list:
    """
    The rows of the update screen. `plan` is plan.build_plan over the stock report (read-only: it decides Marg's packs,
    quantities and prices exactly as a full import would). Writes nothing.
    """
    sheet = plan.sheet
    # this outlet's batches (the history batches of loaded bills are not stock)
    ours = defaultdict(list)
    for b in (Batch.objects.filter(outlet=outlet).exclude(batch_no=HISTORY_BATCH).select_related('product')
              .only('id', 'product_id', 'product__name', 'batch_no', 'expiry_date', 'qty_strips', 'qty_loose', 'pack_size',
                    'pack_unit', 'pack_type', 'mrp', 'purchase_rate', 'landing_rate', 'is_active')):
        ours[rules.name_key(b.product.name)].append(b)       # by name: the batch may sit on a twin spelling of the product
    for batches in ours.values():                              # the active batch that holds stock first, retired copies last
        batches.sort(key=lambda b: (not b.is_active, units_of(b.qty_strips, b.qty_loose, b.pack_size) <= 0))
    unclear = {P.batch_key(i.row.name, i.row.batch) for i in plan.issues if i.kind == P.QTY_UNCLEAR and i.row is not None}
    matched = set()
    rows = []

    def mediflow_side(b):
        return {'batchId': str(b.id), 'mediflowBatch': b.batch_no, 'mediflowExpiry': b.expiry_date.isoformat() if b.expiry_date else None,
                'mediflowUnits': units_of(b.qty_strips, b.qty_loose, b.pack_size), 'mediflowPack': _pack(b.pack_size, b.pack_unit, b.pack_type),
                'mediflowRates': _rates(b.mrp, b.purchase_rate, b.landing_rate, b.pack_size), 'active': b.is_active}

    # Marg rows the plan did not shelve: zero or below zero in Marg (a MediFlow batch then differs from Marg's 0)
    zero_rows = {}
    for r in sheet.rows:
        if r.stock <= 0:
            zero_rows[(rules.name_key(r.name), norm_batch(r.batch))] = r

    for bp in plan.batches:
        pp = plan.products[bp.product_key]
        product = pp.product
        marg_units = bp.packs * bp.pack.size + bp.loose
        row = {
            'key': f'{bp.product_key}|{norm_batch(bp.batch_no)}', 'product': product.name if product else pp.name,
            'productKey': bp.product_key, 'productId': str(product.id) if product else None, 'newProduct': product is None,
            'batch': bp.batch_no, 'expiry': bp.expiry.isoformat() if bp.has_expiry else None,
            'margUnits': marg_units, 'margPack': _pack(bp.pack.size, bp.pack.unit, bp.pack.type),
            'margRates': _rates(bp.prices.mrp, bp.prices.purchase, bp.prices.landing, bp.pack.size),
            'margMrp': float(bp.prices.mrp), 'supplier': bp.row.supplier or '',
        }
        mine = [b for b in ours.get(bp.product_key, []) if b.id not in matched]
        exact = next((b for b in mine if norm_batch(b.batch_no) == norm_batch(bp.batch_no)), None)
        if exact is not None:
            matched.add(exact.id)
            row.update(mediflow_side(exact))
            row['kind'] = SAME if row['mediflowUnits'] == marg_units and exact.is_active else DIFFERENT
        else:
            like = next((b for b in mine if alnum(b.batch_no) and alnum(b.batch_no) == alnum(bp.batch_no)), None)
            if like is None and bp.has_expiry:
                same_month = [b for b in mine if b.expiry_date and (b.expiry_date.year, b.expiry_date.month) == (bp.expiry.year, bp.expiry.month)]
                like = same_month[0] if len(same_month) == 1 else None
            if like is not None:
                matched.add(like.id)
                row.update(mediflow_side(like))
                row['kind'] = LOOKALIKE
            else:
                row['kind'] = NEW
        # Marg's count can be used as it is only when it is certain and counted in the same pack as the MediFlow batch
        # (a batch left at "1 per pack" counts strips where Marg counts tablets: 3 strips must not become 25)
        if P.batch_key(bp.row.name, bp.row.batch) in unclear:
            row['margFits'], row['unclear'], row['note'] = False, True, 'Marg\'s loose part is unclear: type the count'
        if row['kind'] in (DIFFERENT, LOOKALIKE):
            pk = row['mediflowPack']
            if pk['size'] != bp.pack.size:
                row['margFits'] = False
                row['note'] = f'MediFlow counts packs of {pk["size"]}, Marg packs of {bp.pack.size}: type the count'
            elif row.get('margFits', True):
                row['margFits'] = pk['loose'] or marg_units % pk['size'] == 0
            if row['kind'] == DIFFERENT and not row['margFits'] and row['mediflowUnits'] == marg_units:
                row['kind'] = SAME
        if row['kind'] in (NEW, LOOKALIKE) and bp.prices.mrp <= 0:
            row['mrpMissing'] = True
        rows.append(row)

    for name, batches in ours.items():
        for b in batches:
            if b.id in matched:
                continue
            units = units_of(b.qty_strips, b.qty_loose, b.pack_size)
            zero = zero_rows.get((rules.name_key(b.product.name), norm_batch(b.batch_no)))
            if units <= 0 or not b.is_active:
                continue            # nothing on MediFlow's shelf and nothing in Marg: nothing to decide
            row = {'key': f'mf|{b.id}', 'product': b.product.name, 'productKey': name, 'productId': str(b.product_id),
                   'newProduct': False, 'batch': b.batch_no, 'expiry': b.expiry_date.isoformat() if b.expiry_date else None,
                   'margUnits': None, 'margPack': None, 'margRates': None, 'supplier': ''}
            row.update(mediflow_side(b))
            if zero is not None:        # Marg lists the batch with nothing (or less than nothing) on the shelf
                row.update(kind=DIFFERENT, margUnits=0, margPack=row['mediflowPack'], margFits=True,
                           note='Marg shows {} (below zero)'.format(format(zero.stock.normalize(), 'f')) if zero.stock < 0 else '')
            else:
                row['kind'] = ONLY_MEDIFLOW
            rows.append(row)
    order = {k: i for i, k in enumerate(KINDS)}
    rows.sort(key=lambda r: (order[r['kind']], r['product'], r['batch']))
    return rows


# ── the user's choices ─────────────────────────────────────────────────────────────────────────────────────────

def choice_of(row: dict, choices: dict) -> dict | None:
    """{'use': ..., 'units': n?, 'mrp': x?} for a row: its own pick, else the quick button, else the default. None = must choose."""
    picked = (choices.get('rows') or {}).get(row['key'])
    if picked and picked.get('use') in ALLOWED[row['kind']]:
        return picked
    kind, bulk = row['kind'], choices.get('bulk') or 'keep'
    if kind == DIFFERENT:
        if row.get('margFits', True) and (bulk == 'marg' or (bulk == 'marg_if_zero' and row['mediflowUnits'] == 0)):
            return {'use': MARG}
        return {'use': KEEP}
    if kind == NEW:
        return {'use': ADD} if row.get('margFits', True) else None      # Marg's quantity is not certain: the user says
    if kind == LOOKALIKE:
        return None
    return {'use': KEEP}


def apply_bulk_needs(rows: list, choices: dict, action: str) -> None:
    """Set every undecided row ("Needs your choice") according to a quick button, leaving already-decided rows intact."""
    picked = choices.setdefault('rows', {})
    for r in rows:
        if choice_of(r, choices) is not None:
            continue
        if r['kind'] == LOOKALIKE:
            if action == 'same_marg' and r.get('margFits', True):
                picked[r['key']] = {'use': SAME_MARG}
            elif action == 'add' and not r.get('unclear'):
                picked[r['key']] = {'use': ADD}
            else:
                picked[r['key']] = {'use': SAME_KEEP}
        elif r['kind'] == NEW:
            picked[r['key']] = {'use': SKIP}


def target_units(row: dict, c: dict) -> int | None:
    """The MediFlow batch's units after the update (None: the batch is not touched / no new batch)."""
    use = c['use']
    if use in (KEEP, SKIP, SAME_KEEP):
        return None
    if use in (MARG, SAME_MARG, ADD):
        return row['margUnits']
    if use == ZERO:
        return 0
    return int(c.get('units') or 0)       # OWN


def adds_batch(row: dict, c: dict) -> bool:
    """The choice creates a batch: "add" (also "different batch" of a look-alike), or a typed count for a batch only Marg has."""
    return c['use'] == ADD or (row['kind'] == NEW and c['use'] == OWN)


def clean_row_choice(row: dict, raw) -> dict | None:
    """A choice sent by the screen, checked against the row. None removes the row's own pick. Raises ValueError."""
    if raw is None:
        return None
    if not isinstance(raw, dict) or raw.get('use') not in ALLOWED[row['kind']]:
        raise ValueError(f'{row["product"]} ({row["batch"]}): that choice is not possible here.')
    c = {'use': raw['use']}
    if c['use'] == ADD and row.get('unclear'):
        raise ValueError(f'{row["product"]} ({row["batch"]}): Marg\'s loose part is unclear. Type the count instead.')
    if c['use'] in (MARG, SAME_MARG) and not row.get('margFits', True):
        raise ValueError(f'{row["product"]} ({row["batch"]}): Marg\'s count does not fit this pack (it is not sold loose). Type your own number.')
    if c['use'] == OWN:
        try:
            units = int(raw.get('units'))
        except (TypeError, ValueError):
            raise ValueError(f'{row["product"]} ({row["batch"]}): type the quantity.')
        pack = row['mediflowPack'] if row['kind'] != NEW else row['margPack']
        if not 0 <= units <= MAX_UNITS:
            raise ValueError(f'{row["product"]} ({row["batch"]}): the quantity cannot be below 0.')
        if not pack['loose'] and units % pack['size']:
            raise ValueError(f'{row["product"]} ({row["batch"]}): this pack is sold whole only; type whole packs.')
        c['units'] = units
    if row['kind'] in (NEW, LOOKALIKE) and raw.get('mrp') not in (None, ''):
        try:
            mrp = Decimal(str(raw['mrp']))
        except Exception:
            raise ValueError(f'{row["product"]} ({row["batch"]}): MRP must be a number.')
        if not (Decimal('0.01') <= mrp <= Decimal('1000000')):
            raise ValueError(f'{row["product"]} ({row["batch"]}): MRP must be above 0.')
        c['mrp'] = float(mrp)
    return c


def summary(rows: list, choices: dict, now: dict) -> dict:
    """Counts per kind, what the choices change, and the stock totals before / after them."""
    counts = {k: 0 for k in KINDS}
    after = {k: v for k, v in now.items() if not k.startswith('_')}
    held = defaultdict(int, now.get('_held') or {})          # product -> units on the shelf
    changes = needs = no_mrp = 0
    for r in rows:
        counts[r['kind']] += 1
        c = choice_of(r, choices)
        if c is None:
            needs += 1
            continue
        t = target_units(r, c)
        if t is None:
            continue
        adds = adds_batch(r, c)
        before = 0 if adds or not r.get('active', True) else r['mediflowUnits']
        if t == before:
            continue
        changes += 1
        pack = r['margPack'] if adds else r['mediflowPack']
        rates = r['margRates'] if adds else r['mediflowRates']
        if adds and r.get('mrpMissing') and not c.get('mrp'):
            no_mrp += 1
        mrp_unit = c['mrp'] / pack['size'] if adds and c.get('mrp') else rates['mrp']
        d = t - before
        after['packs'] += d / pack['size']
        after['cost'] += d * rates['cost']
        after['mrp'] += d * mrp_unit
        after['batches'] += (before <= 0 < t) - (before > 0 >= t)
        held[r['productId'] or 'new:' + r['productKey']] += d
    after['products'] = sum(1 for v in held.values() if v > 0)
    tidy = lambda d: {k: round(v, 2) if isinstance(v, float) else v for k, v in d.items() if not k.startswith('_')}
    return {'counts': counts, 'changes': changes, 'needChoice': needs, 'addedWithoutMrp': no_mrp,
            'now': tidy(now), 'after': tidy(after)}


def stock_now(outlet) -> dict:
    """The outlet's stock as the screen counts it: batches holding stock, packs, cost and MRP value, products in stock."""
    out = {'batches': 0, 'packs': 0.0, 'cost': 0.0, 'mrp': 0.0, 'products': 0, '_held': {}}
    held = defaultdict(int)
    for strips, loose, size, pr, lr, m, pid in (Batch.objects.filter(outlet=outlet, is_active=True).exclude(batch_no=HISTORY_BATCH)
                                                .values_list('qty_strips', 'qty_loose', 'pack_size', 'purchase_rate', 'landing_rate', 'mrp', 'product_id')):
        units = units_of(strips, loose, size)
        if units <= 0:
            continue
        size = max(int(size or 1), 1)
        out['batches'] += 1
        out['packs'] += units / size
        out['cost'] += units * float(Decimal(lr or pr or 0) / size)
        out['mrp'] += units * float(Decimal(m or 0) / size)
        held[str(pid)] += units
    out['_held'] = dict(held)
    out['products'] = len(held)
    return out


# ── the update ─────────────────────────────────────────────────────────────────────────────────────────────────

def apply_update(run, rows: list, choices: dict, plan, user) -> dict:
    """Write the chosen changes. Call inside transaction.atomic(). Raises ImportRefused (nothing kept) on any doubt."""
    from apps.inventory.ledger_health import open_if_missing
    from apps.inventory.services import post_stock_ledger_entry
    from apps.purchases.models import Distributor

    outlet, on = run.outlet, plan.sheet.as_on
    voucher_no = f'MARG-{str(run.id)[:8].upper()}'
    party = f'{UPDATE_VOUCHER} (stock report of {on:%d-%b-%Y})'
    today = date.today()
    moved, done = [], []
    created_products = {}
    suppliers = {}
    for d in Distributor.objects.filter(outlet=outlet):
        suppliers.setdefault(rules.name_key(d.name), d)

    def ledger(batch, units_delta, actor_rate):
        if not units_delta:
            return
        packs = Decimal(abs(units_delta)) / Decimal(max(batch.pack_size or 1, 1))
        post_stock_ledger_entry(
            outlet=outlet, product=batch.product, batch=batch, txn_type='ADJUSTMENT_IN' if units_delta > 0 else 'ADJUSTMENT_OUT',
            txn_date=today, voucher_type=UPDATE_VOUCHER, voucher_number=voucher_no, party_name=party,
            qty_in=packs if units_delta > 0 else 0, qty_out=packs if units_delta < 0 else 0, rate=actor_rate,
            source_object=None, actor=user, gst_record=False,       # a count correction, not a loss of goods
        )

    for r in rows:
        c = choice_of(r, choices)
        if c is None:
            raise ImportRefused('Some batches still need your choice. Choose for them first.')
        t = target_units(r, c)
        if t is None:
            continue
        if adds_batch(r, c):
            done.append(_add_batch(outlet, plan, r, c, t, created_products, suppliers, ledger))
            continue
        b = Batch.objects.select_for_update(of=('self',)).select_related('product').get(id=r['batchId'], outlet=outlet)
        now_units = units_of(b.qty_strips, b.qty_loose, b.pack_size)
        if now_units != r['mediflowUnits']:
            moved.append(f'{b.product.name} {b.batch_no}')
            continue
        if t == now_units and (b.is_active or t == 0):
            continue
        size = max(int(b.pack_size or 1), 1)
        if t % size and not pack_rules.allows_loose(size, b.pack_type or ''):
            raise ImportRefused(f'{b.product.name} {b.batch_no}: this pack is sold whole only.')
        open_if_missing(outlet, b, Decimal(now_units) / Decimal(size), user)
        b.qty_strips, b.qty_loose = divmod(t, size)
        if t > 0:
            b.is_active = True
        b.save(update_fields=['qty_strips', 'qty_loose', 'is_active'])
        ledger(b, t - now_units, b.purchase_rate or 0)
        done.append({'batchId': str(b.id), 'product': b.product.name, 'batch': b.batch_no, 'before': now_units, 'after': t, 'created': False})
    if moved:
        raise ImportRefused(f'Since the check, {len(moved)} of the batches you are changing were sold or edited in MediFlow '
                            f'({", ".join(moved[:5])}{"…" if len(moved) > 5 else ""}). Please compare again to see the new numbers.')
    return {'changed': done, 'productsCreated': len(created_products)}


def _add_batch(outlet, plan, r, c, units, created_products, suppliers, ledger) -> dict:
    """A batch only Marg has: created with Marg's pack and prices (or the user's MRP), its stock booked as one ledger row."""
    pp = plan.products[r['productKey']]
    product = pp.product
    if product is None:
        product = created_products.get(r['productKey'])
        if product is None:
            pack_rules.raise_if_invalid(pp.create['pack_size'], pp.create['pack_unit'], pp.create['pack_type'])
            product = MasterProduct.objects.create(**pp.create)
            created_products[r['productKey']] = product
    bp = next(b for b in plan.batches if b.product_key == r['productKey'] and norm_batch(b.batch_no) == norm_batch(r['batch']))
    pack = bp.pack
    if pack.errors():
        raise ImportRefused(f'{r["product"]} {r["batch"]}: impossible pack.')
    size = max(pack.size, 1)
    if units % size and not pack.sells_loose:
        raise ImportRefused(f'{r["product"]} {r["batch"]}: this pack is sold whole only.')
    mrp = Decimal(str(c['mrp'])) if c.get('mrp') else bp.prices.mrp
    b = Batch.objects.create(
        outlet=outlet, product=product, batch_no=bp.batch_no, mfg_date=None, expiry_date=bp.expiry,
        mrp=mrp, purchase_rate=bp.prices.purchase, landing_rate=bp.prices.landing,
        pack_size=pack.size, pack_unit=pack.unit, pack_type=pack.type, qty_strips=0, qty_loose=0, opening_qty=ZERO_D,
        rack_location=(bp.row.rack or '')[:100] or None, is_active=True, is_opening_stock=False,
        supplier=suppliers.get(rules.name_key(bp.row.supplier)) if bp.row.supplier else None,
    )
    b.qty_strips, b.qty_loose = divmod(units, size)
    b.save(update_fields=['qty_strips', 'qty_loose'])
    ledger(b, units, bp.prices.purchase)
    return {'batchId': str(b.id), 'product': product.name, 'batch': b.batch_no, 'before': 0, 'after': units, 'created': True}
