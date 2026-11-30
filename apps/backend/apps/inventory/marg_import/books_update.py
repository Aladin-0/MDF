"""
Settings -> Import from Marg -> "Update bills": add Marg's bills, purchases, returns and money entries that MediFlow does
not have yet to an outlet that already works in MediFlow, WITHOUT deleting or changing anything MediFlow holds.

Every daybook voucher gets one kind:

    same       MediFlow has it already (same number, same day)                         -> nothing to do
    lookalike  no such number, but a MediFlow document of the same kind, day, party,   -> default: SKIP (owner's decision,
               amount (within Rs 1) and, for bills, the same medicines (by name: the      2026-11-30); the user may add it
               amount stands for the quantities); a receipt / payment / journal / contra: any MediFlow journal entry of
               that day with the same amount and the same ledgers (counter collections are not vouchers)
               (each MediFlow document answers for one Marg voucher only: a second purchase the same day is "new")
    new        nothing like it                                                         -> default: add it

A quick choice for all look-alikes (skip / add) holds for this import only. Added vouchers are written by the full
import's own writer (books.write_books: documents + journal + voucher lines, never moving stock: the lines use the
MARG-HISTORY batches) and then only what they touch is brought up to date: each ledger once through MediFlow's own
LedgerService.update_balance, the dues of the customers they touch, and the unpaid part of the NEW purchase bills.
MediFlow's existing bills, payments and purchase allocations are never touched (the full import's `settle` is not run).

GST: MediFlow does not record which returns were filed, so months whose GSTR-1 due date (the 11th of the next month) has
passed are reported as "probably filed": a warning, never a block (owner's decision).
"""
import re
from collections import Counter, defaultdict
from datetime import date
from decimal import Decimal

from django.db.models import Count, Sum

from . import books as B
from .apply import ImportRefused
from .master_update import bare
from .parties import note_party
from .rules import name_key

NEW, LOOKALIKE, SAME = 'new', 'lookalike', 'same'
KINDS = (LOOKALIKE, NEW, SAME)
TYPE_OF = {'Sales': 'sale', 'Sale Return': 'sale_return', 'Purchase': 'purchase', 'Purchase Return': 'purchase_return',
           'Receipt': 'receipt', 'Payment': 'payment', 'Journal': 'journal', 'Contra': 'contra'}
TYPES = ('sale', 'sale_return', 'purchase', 'purchase_return', 'receipt', 'payment', 'journal', 'contra')
GST_TYPES = ('sale', 'sale_return', 'purchase', 'purchase_return')
ADD, SKIP = 'add', 'skip'
ALLOWED = {NEW: {ADD, SKIP}, LOOKALIKE: {ADD, SKIP}, SAME: {SKIP}}
CLOSE = Decimal('1.00')
RENUMBERED = re.compile(r'-[A-Z]\d*$')         # amounts within a rupee are "the same amount" (round-off)
ZERO = Decimal('0')


def number_key(number) -> str:
    """A bill number by its letters and digits: the supplier's "JE-00001" typed as "JE00001" in MediFlow is the same."""
    return name_key(number or '')


def mediflow_since(outlet) -> date | None:
    """
    The day the outlet started billing in MediFlow: its first sale bill that was made at the counter (saved within a day of
    its date), not loaded by an import (an import saves old bills long after their date). From that day on, a shop that
    still runs Marg too has its sales in BOTH, and they cannot all be told apart (a counter bill often has no customer, or
    a rounded amount): such Marg bills are skipped unless the user adds them.
    """
    from datetime import timedelta
    from django.db.models import F
    from apps.billing.models import SaleInvoice
    first = (SaleInvoice.objects.filter(outlet=outlet, created_at__lte=F('invoice_date') + timedelta(days=1))
             .order_by('invoice_date').values_list('invoice_date', flat=True).first())
    return first.date() if first else None


def amount_of(entry) -> Decimal:
    """What the voucher is worth: one side of its balanced journal lines (a bill: its grand total)."""
    return sum((a for _, a in entry.lines if a > 0), ZERO)


def gst_month_filed(day: date, today: date | None = None) -> bool:
    """GSTR-1 of a month is due on the 11th of the next month: past that, the month is probably filed."""
    today = today or date.today()
    due = date(day.year + (day.month == 12), day.month % 12 + 1, 11)
    return today > due


def _mediflow_docs(outlet, start: date, end: date) -> dict:
    """MediFlow's documents of these days, per type: dicts with number, day, amount, party words and item names."""
    from apps.accounts.models import DebitNote, Voucher
    from apps.billing.models import SaleInvoice, SaleItem, SalesReturn
    from apps.purchases.models import PurchaseInvoice, PurchaseItem

    docs = defaultdict(list)
    sales = SaleInvoice.objects.filter(outlet=outlet, invoice_date__date__range=(start, end))
    if hasattr(SaleInvoice, 'is_cancelled'):
        sales = sales.exclude(is_cancelled=True)
    items, shown = defaultdict(set), defaultdict(set)
    for inv_id, name in SaleItem.objects.filter(invoice__in=sales).values_list('invoice_id', 'product_name'):
        items[inv_id].add(name_key(name))
        shown[inv_id].add(name or '')
    for s in sales.values('id', 'invoice_no', 'invoice_date', 'grand_total', 'customer__name', 'customer__phone', 'walk_in_name'):
        docs['sale'].append({'id': str(s['id']), 'number': s['invoice_no'] or '', 'day': s['invoice_date'].date(),
                             'time': s['invoice_date'].strftime('%H:%M'), 'amount': s['grand_total'] or ZERO,
                             'party': s['customer__name'] or s['walk_in_name'] or '', 'phone': s['customer__phone'] or '',
                             'items': items.get(s['id'], set()), 'names': shown.get(s['id'], set())})
    for r in SalesReturn.objects.filter(outlet=outlet, return_date__range=(start, end)).values('id', 'return_no', 'return_date', 'total_amount'):
        docs['sale_return'].append({'id': str(r['id']), 'number': r['return_no'] or '', 'day': r['return_date'], 'amount': r['total_amount'] or ZERO,
                                    'party': '', 'items': set()})
    buys = PurchaseInvoice.objects.filter(outlet=outlet, invoice_date__range=(start, end)).exclude(status='SAVED')
    bitems, bshown = defaultdict(set), defaultdict(set)
    for inv_id, name in PurchaseItem.objects.filter(invoice__in=buys).values_list('invoice_id', 'master_product__name'):
        bitems[inv_id].add(name_key(name or ''))
        bshown[inv_id].add(name or '')
    for p in buys.values('id', 'invoice_no', 'invoice_date', 'grand_total', 'distributor__name'):
        docs['purchase'].append({'id': str(p['id']), 'number': p['invoice_no'] or '', 'day': p['invoice_date'], 'amount': p['grand_total'] or ZERO,
                                 'party': p['distributor__name'] or '', 'items': bitems.get(p['id'], set()), 'names': bshown.get(p['id'], set())})
    for d in DebitNote.objects.filter(outlet=outlet, date__range=(start, end)).values('id', 'debit_note_no', 'date', 'total_amount', 'distributor__name'):
        docs['purchase_return'].append({'id': str(d['id']), 'number': d['debit_note_no'] or '', 'day': d['date'], 'amount': d['total_amount'] or ZERO,
                                        'party': d['distributor__name'] or '', 'items': set()})
    kinds_back = {v: k for k, v in B.VOUCHER_KINDS.items()}
    for v in Voucher.objects.filter(outlet=outlet, date__range=(start, end)).values('id', 'voucher_no', 'voucher_type', 'date', 'total_amount', 'narration'):
        typ = TYPE_OF.get(kinds_back.get(v['voucher_type'], ''), '')
        if typ:
            docs[typ].append({'id': str(v['id']), 'number': v['voucher_no'] or '', 'day': v['date'], 'amount': v['total_amount'] or ZERO,
                              'party': v['narration'] or '', 'items': set()})
    return docs


def known_ledgers(outlet) -> dict:
    """The "same one" answers of the last customers & products update: Marg ledger name (norm) -> MediFlow ledger id."""
    from apps.accounts.models import Ledger
    from apps.inventory.models import MargImportRun
    from .parties import norm
    known = (MargImportRun.objects.filter(outlet=outlet, mode='update_master', status='done').order_by('-applied_at')
             .values_list('choices', flat=True).first() or {}).get('known') or {}
    ids = {str(i) for i in Ledger.objects.filter(outlet=outlet, id__in=[v for v in known.values() if v]).values_list('id', flat=True)}
    out = {}
    for key, mid in known.items():
        if key.startswith('L|') and str(mid) in ids:
            out[key[2:]] = mid
    return out


def _money_entries(outlet, start: date, end: date) -> dict:
    """Every MediFlow journal entry of these days that is not a bill (receipts and payments made at the counter are
    "CREDIT_PAYMENT" entries, not vouchers): day -> [{id, amount, ledgers, number}]."""
    from apps.accounts.models import JournalEntry, JournalLine, Voucher
    entries = JournalEntry.objects.filter(outlet=outlet, date__range=(start, end)).exclude(source_type__in=('SALE', 'PURCHASE', 'RETURN'))
    lines = defaultdict(lambda: [ZERO, set()])
    for je_id, lid, dr, cr in JournalLine.objects.filter(journal_entry__in=entries).values_list('journal_entry_id', 'ledger_id', 'debit_amount', 'credit_amount'):
        if dr or cr:
            lines[je_id][0] += dr or ZERO
            lines[je_id][1].add(lid)
    numbers = dict(Voucher.objects.filter(outlet=outlet, date__range=(start, end)).values_list('id', 'voucher_no'))
    out = defaultdict(list)
    for je_id, day, src, src_id, narration in entries.values_list('id', 'date', 'source_type', 'source_id', 'narration'):
        amount, ledgers = lines.get(je_id, (ZERO, set()))
        out[day].append({'id': f'je:{je_id}', 'voucherId': str(src_id) if src == 'VOUCHER' else '', 'day': day, 'amount': amount,
                         'ledgers': frozenset(ledgers), 'number': numbers.get(src_id, '') or (narration or src or '')[:40],
                         'party': (narration or '')[:60], 'items': set()})
    return out


def _same_party(typ, v, doc, aliases=None) -> bool:
    if typ == 'sale':
        got = note_party(v.note)
        if got:                                   # Marg wrote the mobile on the bill
            return doc['phone'] == got[0]
        if name_key(v.party) in ('CASH', ''):     # a counter bill: MediFlow's has no customer either
            return not doc['party'] or not doc['phone']
        return bare(v.party) == bare(doc['party'])
    if typ in ('purchase', 'purchase_return'):
        party = (aliases or {}).get(bare(v.party)) or v.party       # a "same one" answer names MediFlow's supplier
        return bare(party) == bare(doc['party']) or (name_key(v.party) == 'CASH' and 'CASH' in name_key(doc['party']))
    return True       # money entries and sale returns: kind, day and amount


MONEY = ('receipt', 'payment', 'journal', 'contra')


def compare(outlet, books) -> list:
    """The rows of the update screen, one per daybook voucher. Reads only."""
    from apps.accounts.models import Ledger
    entries = books.entries
    if not entries:
        return []
    start, end = min(e.v.day for e in entries), max(e.v.day for e in entries)
    docs = _mediflow_docs(outlet, start, end)
    money = _money_entries(outlet, start, end)
    aliases = known_ledgers(outlet)
    ledgers = B.Ledgers(outlet, aliases)
    alias_names = {bare(name): l.name for name, l in ((n, ledgers.by_norm.get(n)) for n in aliases) if l is not None}
    for l in Ledger.objects.filter(outlet=outlet, id__in=list(aliases.values())).select_related('linked_distributor'):
        if l.linked_distributor_id:
            for name, lid in aliases.items():
                if lid == l.id or str(lid) == str(l.id):
                    alias_names[bare(name)] = l.linked_distributor.name
    by_number = defaultdict(list)
    by_day = defaultdict(list)
    for typ, ds in docs.items():
        for d in ds:
            by_number[(typ, number_key(d['number']), d['day'])].append(d)
            by_day[(typ, d['day'])].append(d)
            # an earlier import gave a number Marg used twice a suffix ("-R", "-R2", "-M"): it is still that voucher
            base = RENUMBERED.sub('', d['number'].strip().upper())
            if base != d['number'].strip().upper():
                by_number[(typ, number_key(base), d['day'])].append(d)
    used = set()
    rows = []
    for i, e in enumerate(entries):
        v = e.v
        typ = TYPE_OF[v.kind]
        amount = amount_of(e)
        got = note_party(v.note) if typ == 'sale' else None
        items = sorted({it.name for it in v.items})
        row = {'key': f'{i}|{typ}|{v.number}|{v.day.isoformat()}', 'index': i, 'type': typ, 'number': v.number, 'date': v.day.isoformat(),
               'party': (got[1] or v.party) if got else v.party, 'phone': got[0] if got else '', 'amount': float(amount),
               'items': items[:8], 'itemCount': len(items), 'note': (v.note or '')[:120],
               'gstFiled': typ in GST_TYPES and gst_month_filed(v.day)}
        same = next((d for d in by_number.get((typ, number_key(v.number), v.day), [])
                     if d['id'] not in used and abs(d['amount'] - amount) <= CLOSE), None) \
            or next((d for d in by_number.get((typ, number_key(v.number), v.day), []) if d['id'] not in used
                     and d['number'].strip().upper() == v.number.strip().upper()), None)
        if same is not None:
            used.add(same['id'])
            if typ in MONEY:
                used.update(d['id'] for d in money.get(v.day, []) if d['voucherId'] == same['id'])
            row['kind'], row['mediflow'] = SAME, _show(same)
            rows.append(row)
            continue
        marg_items = {name_key(n) for n in items}
        if typ in MONEY:
            ids = set()
            for n, _ in e.lines:
                l = ledgers.by_norm.get(B.norm(n)) or ledgers.builtin.get(B.app_key(n))
                if l is None:
                    ids = None
                    break
                ids.add(l.id)
            like = None if ids is None else next(
                (d for d in money.get(v.day, []) if d['id'] not in used and abs(d['amount'] - amount) <= CLOSE and d['ledgers'] == frozenset(ids)), None)
        else:
            like = next((d for d in by_day.get((typ, v.day), []) if d['id'] not in used and abs(d['amount'] - amount) <= CLOSE
                         and _same_party(typ, v, d, alias_names) and (not marg_items or not d['items'] or d['items'] == marg_items)), None)
        if like is not None:
            used.add(like['id'])
            row['kind'], row['mediflow'] = LOOKALIKE, _show(like)
        else:
            row['kind'] = NEW
        rows.append(row)
    return rows


def _show(d) -> dict:
    return {'id': d['id'], 'number': d['number'], 'date': d['day'].isoformat(), 'time': d.get('time', ''), 'party': d['party'],
            'amount': float(d['amount']), 'items': sorted(d.get('names') or d['items'])[:8], 'itemCount': len(d['items'])}


# ── choices ────────────────────────────────────────────────────────────────────────────────────────────────────

def choice_of(row: dict, choices: dict) -> dict:
    picked = (choices.get('rows') or {}).get(row['key'])
    if picked and picked.get('use') in ALLOWED[row['kind']]:
        return picked
    if row['kind'] == NEW:
        since = choices.get('since')
        if since and row['date'] >= since:           # MediFlow has its own bills from that day
            return {'use': SKIP, 'since': True}
        return {'use': (choices.get('bulkNew') or {}).get(row['type']) or ADD}
    if row['kind'] == LOOKALIKE:
        return {'use': choices.get('bulkLike') or SKIP}
    return {'use': SKIP}


def is_change(row: dict, c: dict | None) -> bool:
    return bool(c) and c['use'] == ADD and row['kind'] != SAME


def clean_row_choice(row: dict, raw) -> dict | None:
    if raw is None:
        return None
    if not isinstance(raw, dict) or raw.get('use') not in ALLOWED[row['kind']]:
        raise ValueError(f'{row["number"]}: that choice is not possible here.')
    return {'use': raw['use']}


def summary(rows: list, choices: dict, now: dict | None = None) -> dict:
    counts = {k: 0 for k in KINDS}
    by_type = {t: {k: 0 for k in KINDS} for t in TYPES}
    adds = {t: 0 for t in TYPES}
    money = {t: 0.0 for t in TYPES}
    filed = Counter()
    since_skipped = 0
    for r in rows:
        counts[r['kind']] += 1
        by_type[r['type']][r['kind']] += 1
        c = choice_of(r, choices)
        if c and c.get('since'):
            since_skipped += 1
        if is_change(r, c):
            adds[r['type']] += 1
            money[r['type']] += r['amount']
            if r['gstFiled']:
                filed[r['date'][:7]] += 1
    return {'counts': counts, 'byType': by_type, 'adds': adds, 'money': {k: round(v, 2) for k, v in money.items()},
            'needChoice': 0, 'changes': sum(adds.values()), 'since': choices.get('since'), 'sinceSkipped': since_skipped,
            'gstFiledMonths': [{'month': m, 'documents': n} for m, n in sorted(filed.items())]}


# ── the update ─────────────────────────────────────────────────────────────────────────────────────────────────

def apply_update(run, rows: list, choices: dict, books, user) -> dict:
    """Write the chosen vouchers and bring up to date only what they touch. Call inside transaction.atomic()."""
    from apps.accounts.models import Customer, DebitNote, JournalLine, Ledger, Voucher
    from apps.accounts.services import LedgerService
    from apps.billing.models import SaleInvoice
    from apps.purchases.models import PurchaseInvoice

    outlet = run.outlet
    chosen = [r for r in rows if is_change(r, choice_of(r, choices))]
    if not chosen:
        raise ImportRefused('Nothing to add: every bill is skipped.')
    sub = B.Books(outlet=outlet)
    sub.unit_cost = books.unit_cost
    for r in chosen:
        e = books.entries[r['index']]
        if e.v.number != r['number'] or e.v.day.isoformat() != r['date']:
            raise ImportRefused('The daybook does not match the check any more. Please compare again.')
        sub.entries.append(e)
        sub.counts[e.v.kind] += 1
    from apps.billing.models import SaleInvoice, SalesReturn
    taken = {'sales': {n.upper() for n in SaleInvoice.objects.filter(outlet=outlet).values_list('invoice_no', flat=True)},
             'returns': {n.upper() for n in SalesReturn.objects.filter(outlet=outlet).values_list('return_no', flat=True)},
             'vouchers': {n.upper() for n in Voucher.objects.filter(outlet=outlet).values_list('voucher_no', flat=True)},
             'debit_notes': {n.upper() for n in DebitNote.objects.filter(outlet=outlet).values_list('debit_note_no', flat=True)}}
    advice = 'Run "Update customers & products" with the master file first, then compare the daybook again.'
    # a mobile written on a Marg bill that MediFlow does not know: if the bill is charged to a credit customer that still has
    # the temporary number a master update gave it, that IS the person's mobile (as a full import does); otherwise the
    # mobile becomes a new customer, so the bill lands in that person's history instead of only carrying a name
    known = set(Customer.objects.filter(outlet=outlet).values_list('phone', flat=True))
    lookup = B.Ledgers(outlet, known_ledgers(outlet))
    people, phoned = {}, 0
    for e in sub.entries:
        got = note_party(e.v.note) if e.v.kind == 'Sales' else None
        if not got or got[0] in known:
            continue
        l = lookup.by_norm.get(B.norm(e.v.party))
        holder = l.linked_customer if l is not None else None
        if holder is not None and (holder.phone or '').startswith('TMP-'):
            holder.phone = got[0]
            holder.save(update_fields=['phone'])
            known.add(got[0])
            phoned += 1
            continue
        people.setdefault(got[0], got[1])
    for mobile, who in sorted(people.items()):
        Customer.objects.create(outlet=outlet, name=(who or f'Customer {mobile}')[:255], phone=mobile, customer_type='RETAIL', state_code='27')
    written = B.write_books(sub, B.Ledgers(outlet, known_ledgers(outlet)), B.History(outlet, books), made_by=user, taken=taken,
                            missing_words={'ledgers': advice, 'items': advice})

    # each ledger the new lines touch, once, the way MediFlow posts its own bills
    new_entries = written['journal_ids']
    moves = JournalLine.objects.filter(journal_entry_id__in=new_entries).values('ledger_id').annotate(dr=Sum('debit_amount'), cr=Sum('credit_amount'))
    touched, delta = [], {}
    for m in moves:
        before = Ledger.objects.only('current_balance').get(id=m['ledger_id']).current_balance
        after = LedgerService.update_balance(m['ledger_id'], m['dr'] or ZERO, m['cr'] or ZERO).current_balance
        touched.append(m['ledger_id'])
        delta[m['ledger_id']] = after - before

    # the customers these bills touch: visits and purchases grow by the new bills; what they owe follows their ledger
    new_sales = SaleInvoice.objects.filter(id__in=written['sale_ids'], customer__isnull=False)
    grow = {r['customer_id']: r for r in new_sales.values('customer_id').annotate(n=Count('id'), t=Sum('grand_total'))}
    debtor = {l.linked_customer_id: l for l in Ledger.objects.filter(id__in=touched, linked_customer__isnull=False, group__name='Sundry Debtors')}
    for c in Customer.objects.filter(id__in=set(grow) | set(debtor)):
        g = grow.get(c.id)
        if g:
            c.total_visits = (c.total_visits or 0) + (g['n'] or 0)
            c.total_purchases = (c.total_purchases or ZERO) + (g['t'] or ZERO)
        if c.id in debtor:          # moved by what the new bills add to their ledger only: dues they did not touch stay
            c.outstanding = max((c.outstanding or ZERO) + delta.get(debtor[c.id].id, ZERO), ZERO)
        c.save(update_fields=['total_visits', 'total_purchases', 'outstanding'])

    # the unpaid part of each supplier's NEW bills: what its ledger says is owed beyond what its other bills already carry
    new_buys = list(PurchaseInvoice.objects.filter(id__in=written['purchase_ids']).order_by('-invoice_date', '-invoice_no'))
    for dist in {p.distributor_id for p in new_buys}:
        ledger = Ledger.objects.filter(outlet=outlet, linked_distributor_id=dist).first()
        carried = (PurchaseInvoice.objects.filter(outlet=outlet, distributor_id=dist).exclude(id__in=written['purchase_ids'])
                   .aggregate(v=Sum('outstanding'))['v'] or ZERO)
        left = max((ledger.current_balance if ledger else ZERO) - carried, ZERO)
        for p in (b for b in new_buys if b.distributor_id == dist):
            p.outstanding = min(p.grand_total, left) if left > 0 else ZERO
            p.amount_paid = p.grand_total - p.outstanding
            left -= p.outstanding
            p.save(update_fields=['outstanding', 'amount_paid'])

    made = Counter(e.v.kind for e in sub.entries)
    return {'added': {TYPE_OF[k]: n for k, n in made.items()}, 'renumbered': [f.detail for f in sub.of('renumbered')],
            'ledgersTouched': len(touched), 'customersCreated': len(people), 'mobilesFilled': phoned}
