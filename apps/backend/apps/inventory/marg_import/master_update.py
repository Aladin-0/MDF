"""
Settings -> Import from Marg -> "Update customers & products": bring what is NEW in Marg's master file into an outlet that
already works in MediFlow, WITHOUT deleting or re-balancing anything.

Every Marg ledger (customer / supplier / other ledger) and every Marg item (product) gets one kind:

    new        MediFlow has nothing like it                     -> default: add it (a ledger with Marg's 1 April opening)
    lookalike  MediFlow has one that may be the same            -> the user must say: same one / add as new
               (same GSTIN, the same name without the mobile MediFlow adds, or a name spelled almost the same)
    differ     the same one, but details differ (GSTIN, address, state, PAN, pincode; a product's HSN, GST %, company)
                                                                -> default: keep MediFlow's
    same       nothing to do

Balances of what MediFlow already has are never touched. A product another outlet uses is never changed. Nothing is
deleted. Built on the full import's own planners (parties.build_party_plan, plan.build_plan), so a new ledger lands in
the group, and a new product gets the pack, a full import would give it.
"""
import difflib
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal

from apps.inventory import pack_rules
from apps.inventory.models import MasterProduct

from . import parties
from . import plan as P
from .apply import ImportRefused
from .files import StockSheet
from .rules import name_key

NEW, LOOKALIKE, DIFFER, SAME = 'new', 'lookalike', 'differ', 'same'
KINDS = (LOOKALIKE, NEW, DIFFER, SAME)
TYPES = ('customer', 'supplier', 'ledger', 'product')
ADD, SKIP, SAME_ONE, KEEP, MARG, FILL = 'add', 'skip', 'same', 'keep', 'marg', 'fill'
ALLOWED = {NEW: {ADD, SKIP}, LOOKALIKE: {SAME_ONE, ADD}, DIFFER: {KEEP, MARG, FILL}, SAME: {KEEP}}
BULK_NEW = (ADD, SKIP)
BULK_DIFFER = (KEEP, MARG, FILL)
FIELD_WORDS = {'gstin': 'GSTIN', 'address': 'Address', 'state': 'State', 'pan': 'PAN', 'pincode': 'Pincode',
               'hsn': 'HSN', 'gst': 'GST %', 'company': 'Company'}
MOBILE_SUFFIX = re.compile(r'\s*\(\s*[0-9+\- ]{6,}\s*\)\s*$')
SIMILAR = 0.88


def _blank(v) -> bool:
    return v is None or str(v).strip() in ('', '-', '.', 'None')


def _text(v) -> str:
    return '' if _blank(v) else ' '.join(str(v).split())


def _same(a, b) -> bool:
    return _text(a).upper() == _text(b).upper()


def bare(name) -> str:
    """A ledger name without the "(mobile)" MediFlow adds to a customer's ledger."""
    return name_key(MOBILE_SUFFIX.sub('', name or ''))


def _money(v) -> float:
    return float(Decimal(v or 0))


# ── compare ────────────────────────────────────────────────────────────────────────────────────────────────────

def compare(outlet, groups, ledgers, items) -> tuple:
    """(rows, plan pieces). Reads only. `groups`, `ledgers`, `items`: files.parse_masters / parse_items of the master."""
    from apps.accounts.models import Customer, Ledger
    from apps.purchases.models import Distributor

    pplan = parties.build_party_plan(outlet, groups, ledgers, [])
    ours = list(Ledger.objects.filter(outlet=outlet).select_related('group', 'linked_customer', 'linked_distributor'))
    by_norm = {parties.norm(l.name): l for l in ours}
    by_app = {parties.app_key(l.name): l for l in parties.builtin_ledgers(outlet)}
    by_bare = defaultdict(list)
    by_gstin = defaultdict(list)
    for l in ours:
        by_bare[bare(l.name)].append(l)
        if parties.valid_gstin(l.gstin):
            by_gstin[l.gstin.strip().upper()].append(l)
    # customers / suppliers MediFlow made without a ledger of their own still count as "may be the same"
    loose_people = [('customer', c) for c in Customer.objects.filter(outlet=outlet, ledgers__isnull=True).only('id', 'name', 'phone', 'gstin')]
    loose_people += [('supplier', d) for d in Distributor.objects.filter(outlet=outlet, ledgers__isnull=True).only('id', 'name', 'gstin')]
    names_by_first = defaultdict(list)
    for l in ours:
        k = bare(l.name)
        if k:
            names_by_first[k[:3]].append((k, l))

    rows = []
    for key, lp in pplan.ledgers.items():
        m = lp.marg
        typ = {'customer': 'customer', 'supplier': 'supplier'}.get(lp.role, 'ledger')
        amount, dr_cr = parties.side(lp.opening)
        row = {'key': f'L|{key}', 'type': typ, 'name': m.name, 'group': lp.group, 'opening': _money(amount), 'openingSide': dr_cr,
               'marg': {'gstin': parties.valid_gstin(m.gstin), 'address': _text(m.address), 'state': _text(m.state),
                        'pan': parties.valid_pan(m.pan), 'pincode': _text(m.pincode)}}
        if lp.into_builtin:         # MediFlow's own ledger (Cash, GST, UPI...): never added, never changed
            continue
        mine = by_norm.get(key) or by_app.get(parties.app_key(m.name)) if typ == 'ledger' else by_norm.get(key)
        if mine is not None:
            row.update(_ours(mine))
            diffs = _ledger_diffs(row['marg'], mine)
            row['kind'], row['diffs'] = (DIFFER, diffs) if diffs else (SAME, [])
            rows.append(row)
            continue
        like, why = None, ''
        g = row['marg']['gstin']
        if g and by_gstin.get(g):
            like, why = by_gstin[g][0], 'same GSTIN'
        elif by_bare.get(bare(m.name)):
            like, why = by_bare[bare(m.name)][0], 'same name'
        else:
            k = bare(m.name)
            best = max(((difflib.SequenceMatcher(None, k, other).ratio(), l) for other, l in names_by_first.get(k[:3], [])),
                       default=(0, None), key=lambda t: t[0])
            if best[0] >= SIMILAR:
                like, why = best[1], 'name spelled almost the same'
        if like is None and typ in ('customer', 'supplier'):
            for t, p in loose_people:
                if t == typ and (name_key(p.name) == bare(m.name) or (g and (p.gstin or '').strip().upper() == g)):
                    row.update({'mediflowId': str(p.id), 'mediflowName': p.name, 'mediflowGroup': '',
                                'mediflowWhat': 'customer' if t == 'customer' else 'supplier', 'mediflowLedger': False})
                    row['kind'], row['why'] = LOOKALIKE, 'same name' if name_key(p.name) == bare(m.name) else 'same GSTIN'
                    break
            if row.get('kind'):
                rows.append(row)
                continue
        if like is not None:
            row.update(_ours(like))
            row['kind'], row['why'] = LOOKALIKE, why
        else:
            row['kind'] = NEW
        rows.append(row)

    # products: the full import's own product plan over the master's items (no stock rows)
    plan = P.build_plan(outlet, items, StockSheet(company='', as_on=date.today(), rows=[]))
    for key, pp in plan.products.items():
        it = pp.marg
        if it is None:
            continue
        row = {'key': f'P|{key}', 'type': 'product', 'name': pp.name, 'group': it.company or '',
               'marg': {'hsn': it.hsn if P.rules.valid_hsn(it.hsn) else '', 'gst': P.gst_text(it.gst) if it.gst is not None else '',
                        'company': _text(it.company)},
               'pack': P.pack_text(pp.pack)}
        if pp.product is None:
            row['kind'] = NEW
            rows.append(row)
            continue
        prod = pp.product
        row.update({'mediflowId': str(prod.id), 'mediflowName': prod.name, 'shared': pp.shared})
        ours_vals = {'hsn': prod.hsn_code or '', 'gst': P.gst_text(prod.gst_rate) if prod.gst_rate is not None else '',
                     'company': _text(prod.manufacturer)}
        diffs = []
        for f in ('hsn', 'gst', 'company'):
            a, b = ours_vals[f], row['marg'][f]
            if b and (name_key(a) != name_key(b) if f == 'company' else a != b):
                diffs.append({'field': f, 'label': FIELD_WORDS[f], 'mediflow': a, 'marg': b})
        if diffs and not pp.shared:
            row['kind'], row['diffs'] = DIFFER, diffs
        else:
            row['kind'], row['diffs'] = SAME, []
            if diffs:
                row['note'] = 'Another outlet uses this product: it is not changed'
        rows.append(row)
    order = {k: i for i, k in enumerate(KINDS)}
    rows.sort(key=lambda r: (order[r['kind']], TYPES.index(r['type']), r['name']))
    return rows, pplan, plan


def _ours(l) -> dict:
    who = 'customer' if l.linked_customer_id else 'supplier' if l.linked_distributor_id else 'ledger'
    return {'mediflowId': str(l.id), 'mediflowName': l.name, 'mediflowGroup': l.group.name if l.group_id else '', 'mediflowWhat': who,
            'mediflowLedger': True, 'mediflowBalance': _money(l.current_balance),
            'mediflow': {'gstin': _text(l.gstin), 'address': _text(l.address), 'state': _text(l.state), 'pan': _text(l.pan_no), 'pincode': _text(l.pincode)}}


def _ledger_diffs(marg: dict, l) -> list:
    ours = {'gstin': _text(l.gstin), 'address': _text(l.address), 'state': _text(l.state), 'pan': _text(l.pan_no), 'pincode': _text(l.pincode)}
    return [{'field': f, 'label': FIELD_WORDS[f], 'mediflow': ours[f], 'marg': marg[f]}
            for f in ('gstin', 'address', 'state', 'pan', 'pincode') if marg[f] and not _same(ours[f], marg[f])]


# ── choices ────────────────────────────────────────────────────────────────────────────────────────────────────

def choice_of(row: dict, choices: dict) -> dict | None:
    picked = (choices.get('rows') or {}).get(row['key'])
    if picked and picked.get('use') in ALLOWED[row['kind']] and picked.get('mediflowId', row.get('mediflowId')) == row.get('mediflowId'):
        return picked
    # "same one" answered in an earlier update, for this very pair (Marg's name and MediFlow's record)
    known = (choices.get('known') or {}).get(row['key'])
    if row['kind'] == LOOKALIKE and known and known == row.get('mediflowId'):
        return {'use': SAME_ONE, 'remembered': True}
    if row['kind'] == NEW:
        return {'use': ((choices.get('bulkNew') or {}).get(row['type']) or ADD)}
    if row['kind'] == LOOKALIKE:
        return None
    if row['kind'] == DIFFER:
        return {'use': choices.get('bulkDiffer') or KEEP}
    return {'use': KEEP}


def fields_taken(row: dict, c: dict) -> list:
    """The detail fields a "differ" row takes from Marg: all of them, or only where MediFlow has nothing."""
    if row['kind'] != DIFFER or c['use'] == KEEP:
        return []
    return [d for d in row['diffs'] if c['use'] == MARG or _blank(d['mediflow'])]


def is_change(row: dict, c: dict | None) -> bool:
    if c is None:
        return False
    if row['kind'] in (NEW, LOOKALIKE):
        return c['use'] == ADD
    return bool(fields_taken(row, c))


def clean_row_choice(row: dict, raw) -> dict | None:
    if raw is None:
        return None
    if not isinstance(raw, dict) or raw.get('use') not in ALLOWED[row['kind']]:
        raise ValueError(f'{row["name"]}: that choice is not possible here.')
    c = {'use': raw['use']}
    if row['kind'] == LOOKALIKE:
        c['mediflowId'] = row.get('mediflowId')       # the answer holds only for this pair
    return c


def remembered(rows: list, choices: dict, before: dict) -> dict:
    """The "same one" pairs to carry to the next update of this outlet: the earlier ones plus this update's answers."""
    known = dict(before or {})
    for r in rows:
        c = choice_of(r, choices)
        if r['kind'] == LOOKALIKE and c and c['use'] == SAME_ONE and r.get('mediflowId'):
            known[r['key']] = r['mediflowId']
    return known


def summary(rows: list, choices: dict, now: dict | None = None) -> dict:
    counts = {k: 0 for k in KINDS}
    by_type = {t: {k: 0 for k in KINDS} for t in TYPES}
    adds = {t: 0 for t in TYPES}
    updates = needs = 0
    for r in rows:
        counts[r['kind']] += 1
        by_type[r['type']][r['kind']] += 1
        c = choice_of(r, choices)
        if c is None:
            needs += 1
        elif r['kind'] in (NEW, LOOKALIKE) and c['use'] == ADD:
            adds[r['type']] += 1
        elif fields_taken(r, c):
            updates += 1
    return {'counts': counts, 'byType': by_type, 'adds': adds, 'updates': updates, 'needChoice': needs,
            'changes': sum(adds.values()) + updates}


# ── the update ─────────────────────────────────────────────────────────────────────────────────────────────────

def apply_update(run, rows: list, choices: dict, pplan, plan) -> dict:
    """Add / update what was chosen. Call inside transaction.atomic(). Raises ImportRefused on any doubt."""
    from apps.accounts.models import Customer, Ledger, LedgerGroup
    from apps.purchases.models import Distributor

    outlet = run.outlet
    done = {'customers': 0, 'suppliers': 0, 'ledgers': 0, 'products': 0, 'updated': 0, 'groups': 0}
    added = []
    groups = {g.name: g for g in LedgerGroup.objects.filter(outlet=outlet)}

    def group_of(label):
        if label in groups:
            return groups[label]
        parent_label, nature = pplan.groups[label]
        parent = group_of(parent_label)
        groups[label] = LedgerGroup.objects.create(outlet=outlet, name=label[:100], parent=parent, nature=nature, is_system=False)
        done['groups'] += 1
        return groups[label]

    taken_names = set(Ledger.objects.filter(outlet=outlet).values_list('name', flat=True))
    for r in rows:
        c = choice_of(r, choices)
        if c is None:
            raise ImportRefused('Some names still need your choice ("same one or new?"). Choose for them first.')
        if r['type'] == 'product':
            _product(r, c, plan, done, added)
            continue
        key = r['key'][2:]
        lp = pplan.ledgers[key]
        if r['kind'] in (NEW, LOOKALIKE) and c['use'] == ADD:
            m = lp.marg
            name = m.name[:255]
            if name in taken_names:
                raise ImportRefused(f'A ledger named "{name}" already exists in MediFlow. Choose "same one" for it.')
            group = group_of(lp.group)
            amount, dr_cr = parties.opening_side(lp.opening, group.nature)
            gstin = parties.valid_gstin(m.gstin)
            customer = supplier = None
            if r['type'] == 'customer':
                spec = next((dict(c2) for c2 in pplan.customers if c2.get('ledger') == key), None)
                spec.pop('ledger', None)
                customer = Customer.objects.create(outlet=outlet, **spec)
                done['customers'] += 1
            elif r['type'] == 'supplier':
                supplier = Distributor.objects.create(outlet=outlet, **pplan.suppliers[key])
                done['suppliers'] += 1
            else:
                done['ledgers'] += 1
            l = Ledger.objects.create(
                outlet=outlet, name=name, group=group, opening_balance=amount, balance_type=dr_cr,
                current_balance=parties.natural_balance(amount, dr_cr, group.nature), gstin=gstin, address=m.address,
                state=m.state[:50], pincode=m.pincode[:10], pan_no=parties.valid_pan(m.pan),
                ledger_type='registered' if gstin else 'unregistered', linked_customer=customer, linked_distributor=supplier, is_system=False)
            taken_names.add(name)
            added.append({'type': r['type'], 'name': name, 'ledgerId': str(l.id),
                          'customerId': str(customer.id) if customer else None, 'supplierId': str(supplier.id) if supplier else None})
            continue
        fields = fields_taken(r, c)
        if fields:
            _update_ledger(outlet, r, fields)
            done['updated'] += 1
    return {'done': done, 'added': added}


def _update_ledger(outlet, r, fields):
    """Marg's details onto the ledger (and its customer / supplier). Balances are never touched."""
    from apps.accounts.models import Ledger
    l = Ledger.objects.select_related('linked_customer', 'linked_distributor').get(id=r['mediflowId'], outlet=outlet)
    on_ledger = {'gstin': 'gstin', 'address': 'address', 'state': 'state', 'pan': 'pan_no', 'pincode': 'pincode'}
    lengths = {'state': 50, 'pincode': 10}
    for d in fields:
        value = r['marg'][d['field']]
        setattr(l, on_ledger[d['field']], value[:lengths.get(d['field'], 500)])
    if any(d['field'] == 'gstin' for d in fields):
        l.ledger_type = 'registered' if l.gstin else 'unregistered'
    l.save()
    for person, allowed in ((l.linked_customer, ('gstin', 'address', 'state', 'pan')), (l.linked_distributor, ('gstin', 'address', 'state'))):
        if person is None:
            continue
        changed = []
        for d in fields:
            if d['field'] in allowed and hasattr(person, d['field']):
                setattr(person, d['field'], r['marg'][d['field']] or None)
                changed.append(d['field'])
        if changed:
            person.save(update_fields=changed)


def _product(r, c, plan, done, added):
    key = r['key'][2:]
    pp = plan.products[key]
    if r['kind'] == NEW and c['use'] == ADD:
        pack_rules.raise_if_invalid(pp.create['pack_size'], pp.create['pack_unit'], pp.create['pack_type'])
        if MasterProduct.objects.filter(name__iexact=pp.create['name']).exists():
            return              # made meanwhile (another outlet, another import): nothing to add
        p = MasterProduct.objects.create(**pp.create)
        done['products'] += 1
        added.append({'type': 'product', 'name': p.name, 'productId': str(p.id)})
        return
    fields = fields_taken(r, c)
    if not fields:
        return
    prod = MasterProduct.objects.get(id=r['mediflowId'])
    if pp.shared:
        raise ImportRefused(f'{prod.name} is used by another outlet and is not changed.')
    upd = []
    for d in fields:
        v = r['marg'][d['field']]
        if d['field'] == 'hsn':
            prod.hsn_code = v
            upd.append('hsn_code')
        elif d['field'] == 'gst':
            prod.gst_rate = Decimal(v.rstrip('%'))
            upd.append('gst_rate')
        elif d['field'] == 'company':
            prod.manufacturer = v[:255]
            upd.append('manufacturer')
    prod.save(update_fields=upd)
    done['updated'] += 1
