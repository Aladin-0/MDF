"""
Is a supply inter-state (IGST) or intra-state (CGST + SGST)? ONE rule, in this file.

It used to be decided four ways: sale create compared the customer's and the outlet's state NAMES, the journal did the
same, the GST reports read the GSTIN or digits inside the state name, and the invoice's own `is_interstate` flag
compared `Customer.state_code`, which defaults to '27' and is never sent by the customer form. A Gujarat party entered
as a ledger was billed CGST + SGST while the screen showed IGST, and an out-of-state GSTIN was billed one way and
filed another.

The order of evidence for the other party's state (a customer: their record, then their ledger; a supplier: the ledger,
then the supplier record):
    1. the first two digits of their GSTIN
    2. their state name, mapped to its GST state code
    3. a state name that cannot be mapped is compared with the outlet's state name
    4. nothing known: intra-state
`Customer.state_code` is deliberately not read.

A bill stores the answer (`SaleInvoice.place_of_supply`, `is_interstate`, the CGST/SGST/IGST amounts); the journal and
the GST reports read what the bill stored. The screen's copy of this rule is `apps/frontend/lib/gstState.ts`.
"""
import re
from typing import NamedTuple

from apps.core.models import _STATE_CODES


def _norm(name) -> str:
    return re.sub(r'[^a-z]', '', str(name or '').lower().replace('&', 'and'))


_BY_NAME = {_norm(name): code for name, code in _STATE_CODES.items()}
_BY_NAME.update({
    'orissa': '21',
    'pondicherry': '34',
    'uttaranchal': '05',
    'chattisgarh': '22',
    'newdelhi': '07',
    'nctofdelhi': '07',
    'jammuandkashmir': '01',
    'andamanandnicobar': '35',
    'dadraandnagarhaveli': '26',
    'damananddiu': '26',
})
VALID_CODES = frozenset(_STATE_CODES.values()) | {'25', '28', '97'}   # old Daman & Diu, old Andhra, Other Territory


def code_from_gstin(gstin) -> str:
    text = str(gstin or '').strip()
    return text[:2] if len(text) >= 2 and text[:2] in VALID_CODES else ''


def code_from_state(state) -> str:
    """A state name ('Gujarat', 'gujarat '), a code ('24') or both ('24-Gujarat') -> '24'. Unknown -> ''."""
    text = str(state or '').strip()
    if not text:
        return ''
    by_name = _BY_NAME.get(_norm(text))
    if by_name:
        return by_name
    m = re.search(r'(?<!\d)(\d{2})(?!\d)', text)
    return m.group(1) if m and m.group(1) in VALID_CODES else ''


def outlet_state_code(outlet) -> str:
    """The shop's own state: the state it is set up in (what billing has always used), else its GSTIN's."""
    if outlet is None:
        return ''
    return (code_from_state(getattr(outlet, 'state', '')) or code_from_gstin(getattr(outlet, 'gstin', ''))
            or str(getattr(outlet, 'state_code', '') or ''))


class Supply(NamedTuple):
    interstate: bool
    pos: str          # place of supply: 2-digit state code, '' when it cannot be named
    party_code: str   # the other party's own state code, '' when unknown


def decide_supply(outlet, party=None, ledger=None) -> Supply:
    """
    `party` is a Customer or Distributor (or None for a walk-in); `ledger` is their ledger when the caller has it,
    otherwise the party's linked ledgers are looked up (for a customer, only if the record does not settle it).
    """
    home = outlet_state_code(outlet)
    if party is None and ledger is None:
        return Supply(False, home, '')

    def ledgers():
        if ledger is not None:
            return [ledger]
        related = getattr(party, 'ledgers', None)
        if related is None or getattr(party, 'pk', None) is None:
            return []
        return list(related.filter(outlet=outlet).order_by('created_at')) if outlet is not None else []

    found = None          # looked up at most once

    def linked():
        nonlocal found
        if found is None:
            found = ledgers()
        return found

    from apps.purchases.models import Distributor
    supplier = isinstance(party, Distributor)

    def sources():
        # a customer's own record leads (the billing screen reads it first); for a supplier the ledger does (it is what
        # the purchase screen shows and what gets edited)
        if supplier:
            yield from linked()
            yield party
        else:
            if party is not None:
                yield party
            yield from linked()

    present = lambda: (s for s in sources() if s is not None)      # noqa: E731
    code = next((c for c in (code_from_gstin(getattr(s, 'gstin', '')) for s in present()) if c), '')
    name = ''
    if not code:
        for source in present():
            state = str(getattr(source, 'state', '') or '').strip()
            if not state:
                continue
            code = code_from_state(state)
            if code:
                break
            name = name or state

    if code and home:
        interstate = code != home
        return Supply(interstate, code if interstate else home, code)
    home_name = getattr(outlet, 'state', '') if outlet is not None else ''
    if name and home_name:
        interstate = _norm(name) != _norm(home_name)
        return Supply(interstate, '' if interstate else home, '')
    return Supply(False, home, code)


def bill_is_interstate(invoice) -> bool:
    """The tax type a saved bill carries: its own amounts first, the rule only for a bill that has no tax on it."""
    if (invoice.igst_amount or 0) > 0:
        return True
    if (invoice.cgst_amount or 0) > 0 or (invoice.sgst_amount or 0) > 0:
        return False
    pos = code_from_state(invoice.place_of_supply)
    home = outlet_state_code(invoice.outlet)
    if pos and home:
        return pos != home
    return decide_supply(invoice.outlet, invoice.customer).interstate
