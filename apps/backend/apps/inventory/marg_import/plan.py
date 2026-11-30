"""Work out what loading the files would change. Reads the catalogue; writes nothing."""
import dataclasses
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from apps.core.models import Outlet
from apps.inventory import ledger_health
from apps.inventory.models import MasterProduct

from . import rules
from .files import MargItem, StockRow, StockSheet
from .rules import Pack, name_key

# What the shop must look at. The first two stop a real load until they are answered (or explicitly waved through).
MRP_MISSING = 'mrp_missing'
QTY_UNCLEAR = 'qty_unclear'
COST_ABOVE_MRP = 'cost_above_mrp'
COST_PER_PIECE = 'cost_per_piece'
TAX_MISSING = 'tax_missing'
NEGATIVE_STOCK = 'negative_stock'
BLOCKING = (MRP_MISSING, QTY_UNCLEAR)


@dataclass
class Answers:
    """What the shop wrote back in the Excel lists (report.read_answers). Keys are name keys, so spelling does not matter."""
    mrp: dict = field(default_factory=dict)         # (product key, batch) -> Decimal
    cost: dict = field(default_factory=dict)        # (product key, batch) -> Decimal, the cost of one full pack
    loose: dict = field(default_factory=dict)       # (product key, batch) -> int, loose pieces
    pack_size: dict = field(default_factory=dict)   # product key -> int, units in one pack
    tax: dict = field(default_factory=dict)         # product key -> (hsn or '', gst or None)
    stock: dict = field(default_factory=dict)       # (product key, batch) -> int, whole packs counted on the shelf (rows Marg shows below zero)


def batch_key(product_name, batch_text) -> tuple:
    return name_key(product_name), ' '.join((batch_text or '').upper().split())


# ── the user's choices where MediFlow and Marg disagree (Settings -> Import from Marg, "Differences") ─────────────
# Pack SIZE is not a choice: Marg counts its stock, cost and MRP in its own pack, so the size always follows Marg when
# Marg has one (MediFlow's only fills a blank). The pack's LABEL (unit and type) is.
CHOICE_FIELDS = {
    'hsn': 'HSN code', 'gst': 'GST %', 'label': 'Pack type (unit)', 'manufacturer': 'Company', 'mrp': 'MRP of a batch',
}
MEDIFLOW, MARG, EACH = 'mediflow', 'marg', 'each'
# shown, never chosen: the pack sizes Marg changes (its stock is counted in them)
INFO_FIELDS = {'size': "Pack size (Marg's is used)"}


@dataclass
class Choices:
    """
    use          field -> MEDIFLOW / MARG / EACH. A field not set keeps the loader's own rule (Marg's value; for the
                 company, MediFlow's), so no choices at all loads exactly what the commands load.
    fill_blanks  where one side is empty, use the other (HSN / GST / company / pack label from MediFlow's product).
    picks        field -> {row key: {'use', 'mediflow', 'marg'}}: one row's answer under EACH. It holds the two values it
                 was made against; if either changed since, the pick no longer counts (the row needs choosing again).
    """
    use: dict = field(default_factory=dict)
    fill_blanks: bool = False
    picks: dict = field(default_factory=dict)

    @classmethod
    def from_json(cls, data) -> 'Choices':
        data = data or {}
        use = {k: v for k, v in (data.get('use') or {}).items() if k in CHOICE_FIELDS and v in (MEDIFLOW, MARG, EACH)}
        picks = {k: v for k, v in (data.get('picks') or {}).items() if k in CHOICE_FIELDS and isinstance(v, dict)}
        return cls(use=use, fill_blanks=bool(data.get('fillBlanks')), picks=picks)

    def decide(self, fld, row_key, mediflow_text, marg_text):
        """MEDIFLOW / MARG, or None (= the loader's own rule; also an EACH row nobody chose yet)."""
        mode = self.use.get(fld)
        if mode in (MEDIFLOW, MARG):
            return mode
        if mode == EACH:
            p = self.picks.get(fld, {}).get(row_key)
            if isinstance(p, dict) and p.get('use') in (MEDIFLOW, MARG) and p.get('mediflow') == mediflow_text and p.get('marg') == marg_text:
                return p['use']
        return None


def pack_text(pack: Pack) -> str:
    """How a shop says it: "strip of 10 tablet", "pack of 20 bottle", "1 tablet" (sold one by one)."""
    if pack.size <= 1:
        return f'1 {pack.unit} (sold one by one)'
    if pack.unit == pack.type:
        return f'pack of {pack.size} {pack.unit}'
    return f'{pack.type} of {pack.size} {pack.unit}'


def gst_text(v) -> str:
    return '' if v is None else f'{Decimal(v).normalize():f}%'


def mrp_text(v) -> str:
    return f'Rs {rules.money(v)}'


@dataclass
class Issue:
    kind: str
    product: str
    row: StockRow | None = None
    detail: dict = field(default_factory=dict)


@dataclass
class ProductPlan:
    key: str
    name: str                        # the spelling a new product gets / the catalogue's own name
    marg: MargItem | None
    product: MasterProduct | None    # the catalogue entry this item maps to (None: it will be created)
    twins: list                      # the same item under another spelling
    shared: bool                     # another outlet uses it: never changed
    in_stock: bool
    pack: Pack
    pack_source: str
    create: dict | None = None
    changes: dict = field(default_factory=dict)   # field -> (old, new)


@dataclass
class BatchPlan:
    row: StockRow
    product_key: str
    batch_no: str
    expiry: date
    has_expiry: bool
    prices: rules.Prices
    packs: int
    loose: int
    pack: Pack

    @property
    def units(self) -> int:
        return self.packs * self.pack.size + self.loose

    @property
    def packs_decimal(self) -> Decimal:
        return ledger_health.packs(self.units, self.pack.size)

    @property
    def landing_value(self) -> Decimal:
        return rules.money(self.packs_decimal * self.prices.landing)


@dataclass
class Plan:
    outlet: Outlet
    sheet: StockSheet
    products: dict = field(default_factory=dict)   # name key -> ProductPlan
    batches: list = field(default_factory=list)
    issues: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    marg_opening: list = field(default_factory=list)   # (product key, qty, value, rate): Marg's stock on the first day of its books
    differences: list = field(default_factory=list)    # where MediFlow and Marg both have a value and disagree (see Choices)
    filled: list = field(default_factory=list)         # blanks filled from the other side (Choices.fill_blanks)
    choices: Choices = field(default_factory=Choices)
    old_mrp: dict = field(default_factory=dict)        # (product id, batch) -> (MRP, pack size) of this outlet's batches now

    @property
    def books_start(self) -> date:
        """The first day of the financial year the stock report falls in (Indian year: 1 April)."""
        on = self.sheet.as_on
        return date(on.year if on.month >= 4 else on.year - 1, 4, 1)

    def of(self, kind) -> list:
        return [i for i in self.issues if i.kind == kind]

    @property
    def blocking(self) -> list:
        return [i for i in self.issues if i.kind in BLOCKING]

    def totals(self) -> dict:
        on = self.sheet.as_on
        return {
            'batches': len(self.batches),
            'products_in_stock': len({b.product_key for b in self.batches}),
            'whole_packs': sum(b.packs for b in self.batches),
            'loose_units': sum(b.loose for b in self.batches),
            'landing_value': sum((b.landing_value for b in self.batches), Decimal('0')),
            'sheet_value_of_loaded_rows': sum((b.row.value for b in self.batches), Decimal('0')),
            'with_expiry': sum(1 for b in self.batches if b.has_expiry),
            'already_expired': sum(1 for b in self.batches if b.has_expiry and b.expiry < on),
            'products_to_create': sum(1 for p in self.products.values() if p.create),
            'products_to_update': sum(1 for p in self.products.values() if p.changes),
            'marg_opening_stock': sum((v for _, _, v, _ in self.marg_opening), Decimal('0')),
        }


# ── the catalogue ────────────────────────────────────────────────────────────────────────────────────────────────

def _outlet_path(model, depth=2):
    """How to get from a row of `model` to its outlet ("outlet", "invoice__outlet"), or None when it has none."""
    for f in model._meta.fields:
        if f.is_relation and f.related_model is Outlet:
            return f.name
    if depth > 1:
        for f in model._meta.fields:
            if f.is_relation and f.many_to_one and f.related_model not in (model, MasterProduct):
                sub = _outlet_path(f.related_model, depth - 1)
                if sub:
                    return f'{f.name}__{sub}'
    return None


def products_used_elsewhere(outlet) -> set:
    """
    Ids of products something OUTSIDE this outlet points at (a batch, a purchase line, an OCR alias, a PO line...).
    The catalogue is shared by every outlet, so these are never edited by an import for one outlet. A table whose
    outlet cannot be worked out counts as "elsewhere": when in doubt the product is left alone.
    """
    used = set()
    for rel in MasterProduct._meta.related_objects:
        model, fk = rel.related_model, rel.field.name
        qs = model._base_manager.filter(**{f'{fk}__isnull': False})
        path = _outlet_path(model)
        if path:
            qs = qs.exclude(**{path: outlet})
        used.update(qs.values_list(f'{fk}_id', flat=True).distinct())
    return used


def _choose(candidates, sheet_name, elsewhere):
    """
    One catalogue entry for an item that exists under several spellings: the stock sheet's spelling (the real one),
    else one another outlet already uses, else the fuller name (the copy that kept its `*` and `/`), else the older.
    """
    def score(p):
        return (
            bool(sheet_name) and rules.same_spelling(p.name, sheet_name),
            p.id in elsewhere,
            len(' '.join(p.name.split())),
            -p.created_at.timestamp(),
        )
    return max(candidates, key=score)


def _pack_of(p) -> Pack:
    return Pack(int(p.pack_size or 1), p.pack_unit or '', p.pack_type or '')


def _diff(plan, fld, key, product, batch, mediflow, marg, decided):
    plan.differences.append({'field': fld, 'key': key, 'product': product, 'batch': batch, 'mediflow': mediflow, 'marg': marg,
                             'use': decided or (MEDIFLOW if fld == 'manufacturer' else MARG), 'chosen': decided is not None})


def build_plan(outlet, items, sheet: StockSheet, answers: Answers | None = None, choices: Choices | None = None) -> Plan:
    answers = answers or Answers()
    choices = choices or Choices()
    plan = Plan(outlet=outlet, sheet=sheet)
    # this outlet's own batches now: the MRP MediFlow has for the same batch (a suggestion for a blank, or a difference)
    old_mrp = {}
    from apps.inventory.models import Batch
    for pid, bno, mrp, size in Batch.objects.filter(outlet=outlet, is_active=True, mrp__gt=0).values_list('product_id', 'batch_no', 'mrp', 'pack_size'):
        old_mrp[(pid, ' '.join((bno or '').upper().split()))] = (mrp, int(size or 1))
    plan.old_mrp = old_mrp
    plan.choices = choices

    marg = {}
    for it in items:
        k = name_key(it.name)
        if not k:
            continue
        if k in marg:
            plan.notes.append(f'Marg has two items that read the same without punctuation: "{marg[k].name}" and "{it.name}". The first is used.')
            continue
        marg[k] = it
    rows = defaultdict(list)
    for r in sheet.rows:
        rows[name_key(r.name)].append(r)

    catalogue = defaultdict(list)
    for p in MasterProduct.objects.all():
        catalogue[name_key(p.name)].append(p)
    elsewhere = products_used_elsewhere(outlet)

    for key in sorted(set(marg) | set(rows)):
        item, its_rows = marg.get(key), rows.get(key, [])
        sheet_name = its_rows[0].name if its_rows else ''
        candidates = catalogue.get(key, [])
        product = _choose(candidates, sheet_name, elsewhere) if candidates else None
        shared = bool(product) and product.id in elsewhere

        marg_hsn, marg_gst = (item.hsn, item.gst) if item else ('', None)
        hsn, gst = marg_hsn, marg_gst
        if hsn and not rules.valid_hsn(hsn):
            hsn, gst = '', None     # a slip in Marg ("005", 0%): the whole tax line goes to the shop, nothing is overwritten with it
        mine = product if product is not None and not shared else None      # a product this import may change
        if mine is not None:
            p_hsn = (mine.hsn_code or '').strip() if rules.valid_hsn(mine.hsn_code) else ''
            p_gst = mine.gst_rate if p_hsn else None          # a GST rate without an HSN code is the model's default, not data
            if hsn and p_hsn and hsn != p_hsn:
                d = choices.decide('hsn', key, p_hsn, hsn)
                _diff(plan, 'hsn', key, mine.name, '', p_hsn, hsn, d)
                if d == MEDIFLOW:
                    hsn = p_hsn
            if gst is not None and p_gst is not None and Decimal(gst) != Decimal(p_gst):
                d = choices.decide('gst', key, gst_text(p_gst), gst_text(gst))
                _diff(plan, 'gst', key, mine.name, '', gst_text(p_gst), gst_text(gst), d)
                if d == MEDIFLOW:
                    gst = p_gst
        if choices.fill_blanks and product is not None:
            # the values this load uses; a product other outlets use is still never changed (no pp.changes for it)
            c_hsn = (product.hsn_code or '').strip() if rules.valid_hsn(product.hsn_code) else ''
            if not hsn and c_hsn:
                hsn = c_hsn
                plan.filled.append({'field': 'hsn', 'product': product.name, 'value': c_hsn})
            if gst is None and c_hsn:
                gst = product.gst_rate
                plan.filled.append({'field': 'gst', 'product': product.name, 'value': gst_text(product.gst_rate)})
        if key in answers.tax:
            a_hsn, a_gst = answers.tax[key]
            hsn, gst = a_hsn or hsn, a_gst if a_gst is not None else gst
        conversion = answers.pack_size.get(key) or rules.usable_conversion(item.conversion if item else 0)
        if item and item.conversion and not rules.usable_conversion(item.conversion) and item.conversion != 1:
            plan.notes.append(f'{item.name}: Marg says {item.conversion} units in one pack, which cannot be right. It is treated as sold one by one.')
        kind = rules.kind_of(sheet_name or (item.name if item else ''), item.unit if item else '', item.pack_text if item else '')
        pack, source = rules.decide_pack(kind, conversion, _pack_of(product) if product else None, keep_label=shared)
        if mine is not None:
            old = _pack_of(mine)
            alt = Pack(pack.size, old.unit, old.type)          # MediFlow's label on Marg's size
            usable = not old.errors() and not alt.errors() and (alt.sells_loose or not pack.sells_loose)
            if usable and (alt.unit, alt.type) != (pack.unit, pack.type):
                d = choices.decide('label', key, pack_text(alt), pack_text(pack))
                _diff(plan, 'label', key, mine.name, '', pack_text(alt), pack_text(pack), d)
                if d == MEDIFLOW:
                    pack = alt
        if product is not None and int(product.pack_size or 1) != pack.size:
            # not a choice (Marg's stock, cost and MRP are counted in Marg's pack), but the user is told before importing
            before = _pack_of(product)
            plan.differences.append({
                'field': 'size', 'key': key, 'product': product.name, 'batch': '',
                'mediflow': pack_text(before), 'marg': pack_text(pack) + (' (this outlet only: the product card stays, another outlet uses it)' if shared else ''),
                'use': MARG, 'chosen': True, 'shared': shared,
            })

        pp = ProductPlan(
            key=key, name=product.name if product else (sheet_name or item.name), marg=item, product=product,
            twins=[c for c in candidates if c is not product], shared=shared, in_stock=bool(its_rows), pack=pack, pack_source=source,
        )
        company = (item.company if item else '') or (its_rows[0].company if its_rows else '')
        if product is None:
            pp.create = dict(
                name=pp.name[:255], composition='.', manufacturer=company[:255], category=company[:100],
                drug_type='surgical' if kind == 'piece' else 'allopathy', schedule_type='OTC', hsn_code=hsn or None,
                gst_rate=gst if gst is not None else Decimal('0'), pack_size=pack.size, pack_unit=pack.unit, pack_type=pack.type,
                mrp=max([r.mrp for r in its_rows] or [Decimal('0')]),
            )
        elif not shared:
            if hsn and hsn != (product.hsn_code or ''):
                pp.changes['hsn_code'] = (product.hsn_code, hsn)
            if gst is not None and gst != product.gst_rate:
                pp.changes['gst_rate'] = (product.gst_rate, gst)
            if company and rules.is_blank_text(product.manufacturer):
                pp.changes['manufacturer'] = (product.manufacturer, company[:255])
            elif company and name_key(company) != name_key(product.manufacturer):      # Marg's export drops '&' and "'"
                d = choices.decide('manufacturer', key, product.manufacturer, company[:255])
                _diff(plan, 'manufacturer', key, product.name, '', product.manufacturer, company[:255], d)
                if d == MARG:
                    pp.changes['manufacturer'] = (product.manufacturer, company[:255])
            old = _pack_of(product)
            for f, was, now in (('pack_size', old.size, pack.size), ('pack_unit', old.unit, pack.unit), ('pack_type', old.type, pack.type)):
                if was != now:
                    pp.changes[f] = (was, now)
        plan.products[key] = pp
        if item and item.opening_value:
            plan.marg_opening.append((key, item.opening_qty, item.opening_value, item.opening_rate))

        if not hsn or gst is None:
            plan.issues.append(Issue(TAX_MISSING, pp.name, detail={
                'in_stock': pp.in_stock, 'hsn': marg_hsn, 'gst': marg_gst,
                'catalogue_hsn': product.hsn_code if product else '', 'catalogue_gst': product.gst_rate if product else None,
            }))

        for r in its_rows:
            _plan_row(plan, pp, r, gst, answers)
    return plan


def _plan_row(plan, pp, r, gst, answers):
    bkey = batch_key(r.name, r.batch)
    if r.stock <= 0:
        counted = answers.stock.get(bkey)
        if not counted:          # the shop has not counted it (or found none): nothing to shelve
            if r.stock < 0 and counted is None:
                plan.issues.append(Issue(NEGATIVE_STOCK, r.name, r))
            return
        r = dataclasses.replace(r, stock=Decimal(counted))      # Marg is wrong; the shop's count is the stock
    qty = rules.read_quantity(r.stock, pp.pack.size)
    loose = qty.loose
    if bkey in answers.loose and 0 <= answers.loose[bkey] < max(pp.pack.size, 1):
        loose = answers.loose[bkey]
    if loose is None:
        plan.issues.append(Issue(QTY_UNCLEAR, r.name, r, {'pack_size': pp.pack.size, 'choices': qty.choices, 'packs': qty.packs}))
        loose = 0      # the whole packs are loaded; the part is reported, never guessed
    if loose and not pp.pack.sells_loose:
        plan.issues.append(Issue(QTY_UNCLEAR, r.name, r, {'pack_size': pp.pack.size, 'choices': (loose,), 'packs': qty.packs,
                                                          'why': 'another outlet uses this product with a pack that cannot be sold loose'}))
        loose = 0
    if not qty.packs and not loose:
        return         # nothing certain to put on the shelf for this row (it is on the unclear list)

    mrp = answers.mrp.get(bkey, r.mrp)
    stored_no = ' '.join((r.batch or rules.NO_BATCH)[:100].upper().split())      # the batch number as it is saved
    old = plan.old_mrp.get((pp.product.id, stored_no)) if pp.product is not None else None
    old = old if old and old[1] == pp.pack.size else None       # only the same batch counted in the same pack
    suggest = None
    if old and bkey not in answers.mrp:
        if r.mrp > 0 and rules.money(old[0]) != rules.money(r.mrp):
            row = f'{pp.key}|{bkey[1]}'
            d = plan.choices.decide('mrp', row, mrp_text(old[0]), mrp_text(r.mrp))
            _diff(plan, 'mrp', row, r.name, r.batch or '', mrp_text(old[0]), mrp_text(r.mrp), d)
            if d == MEDIFLOW:
                mrp = old[0]
        elif r.mrp <= 0:
            suggest = old[0]       # shown to the user to accept; never filled in by itself (an MRP is never invented)
    p = rules.prices(answers.cost.get(bkey, r.cost), r.purchase_price, mrp, gst)
    if bkey in answers.cost:     # the shop gave the cost of a full pack: the purchase rate follows it
        p = rules.prices(answers.cost[bkey], 0, p.mrp, gst)
    if p.mrp <= 0:
        plan.issues.append(Issue(MRP_MISSING, r.name, r, {'suggest': suggest} if suggest else {}))
    elif p.landing > p.mrp:
        plan.issues.append(Issue(COST_ABOVE_MRP, r.name, r, {'landing': p.landing, 'mrp': p.mrp}))
    if bkey not in answers.cost and rules.cost_looks_per_piece(p.landing, p.mrp, pp.pack.size):
        plan.issues.append(Issue(COST_PER_PIECE, r.name, r, {'pack_size': pp.pack.size, 'landing': p.landing, 'mrp': p.mrp}))

    expiry = rules.parse_expiry(r.expiry)
    plan.batches.append(BatchPlan(
        row=r, product_key=pp.key, batch_no=(r.batch or rules.NO_BATCH)[:100], expiry=expiry or rules.NO_EXPIRY,
        has_expiry=expiry is not None, prices=p, packs=qty.packs, loose=loose, pack=pp.pack,
    ))

