from datetime import datetime, date, timedelta
from typing import Dict, Any, List
from decimal import Decimal
from django.utils import timezone
from django.db import transaction
from django.db.models import Sum

from apps.core.models import Outlet
from apps.inventory.models import Batch, MasterProduct
from apps.billing.models import SaleInvoice, SaleItem, ScheduleHRegister, CreditAccount, CreditTransaction, LedgerEntry, InvoicePayment
from apps.accounts.models import Staff, Customer, Ledger, JournalEntry
from apps.accounts.services import LedgerService
from apps.accounts.journal_service import _get_ledger, _create_lines_and_update_balances, post_sale_invoice
from apps.billing.services import validate_sale_price, fefo_batch_select, schedule_h_validate, schedule_cart_from_catalogue
from apps.billing.utils.item_amounts import (resolve_item_amounts, split_amounts, MAX_ROUND_OFF, bill_discount_rupees,
                                            line_amounts_before_bill_discount, split_tax, header_rates)
from apps.core.gst_state import decide_supply, bill_is_interstate
from apps.billing.utils.pricing import line_cost_floor

class SaleServiceError(Exception):
    pass


class StaleSaleEdit(SaleServiceError):
    """The bill changed after the client loaded it (someone else edited / cancelled it). Maps to HTTP 409."""


def check_not_stale(invoice, expected_raw):
    """Refuse an edit made from an out-of-date copy. No token sent, or a never-edited legacy row, skips the check."""
    if not expected_raw or invoice.updated_at is None:
        return
    expected = parse_client_datetime(expected_raw) if isinstance(expected_raw, str) else None
    if expected is None:
        raise SaleServiceError('expectedUpdatedAt is not a valid timestamp.')
    current = invoice.updated_at
    if timezone.is_aware(current) != timezone.is_aware(expected):
        current = current.replace(tzinfo=None) if timezone.is_aware(current) else current
        expected = expected.replace(tzinfo=None) if timezone.is_aware(expected) else expected
    if abs((current - expected).total_seconds()) > 0.001:
        raise StaleSaleEdit('This bill changed since you opened it. Reload it and try again.')


def touch(invoice):
    """Advance the version stamp. auto_now only fires for fields named in update_fields, and most saves here list them."""
    SaleInvoice.objects.filter(pk=invoice.pk).update(updated_at=timezone.now())
    invoice.refresh_from_db(fields=['updated_at'])


VALID_BILLING_BASIS = ('MRP', 'PTR', 'PTS')


def parse_client_datetime(raw):
    """
    Parse an invoice date sent by the browser into what the database stores (naive IST when USE_TZ is off).

    The browser sends `new Date(...).toISOString()`, i.e. UTC with a trailing 'Z'. The edit path used to do
    `str(raw).rstrip('Z')` and read the UTC wall-clock time as if it were IST, so EVERY edit moved the bill
    back by 5h30m (a bill at 03:00 IST landed on the previous day, which also moved its stock-ledger and
    journal dates). The create path parses it correctly; this makes edit do the same.
    """
    from django.conf import settings
    from django.utils import timezone
    from django.utils.dateparse import parse_datetime, parse_date
    text = str(raw).strip()
    parsed = parse_datetime(text)
    if parsed is None:
        only_date = parse_date(text[:10])
        if only_date is None:
            raise SaleServiceError(f"Invalid invoiceDate: {raw!r}")
        parsed = datetime.combine(only_date, datetime.min.time())
    if timezone.is_aware(parsed):
        parsed = timezone.localtime(parsed)            # to the pharmacy's timezone (IST)
    elif settings.USE_TZ:
        parsed = timezone.make_aware(parsed)
    if not settings.USE_TZ and timezone.is_aware(parsed):
        parsed = parsed.replace(tzinfo=None)
    return parsed


def resolve_edited_invoice_date(raw, existing):
    """
    The date an edit should store. The edit form only carries minutes (no seconds), so a bill saved untouched
    comes back as e.g. 21:55:00 for a bill made at 21:55:40. Stored as-is, that drops the bill below any other bill
    made in the same minute and scrambles the serial order. When the form's date is the bill's own date to the
    minute, keep the stored one (seconds included); a date the user really changed is taken as sent.
    """
    if not raw:
        return existing
    parsed = parse_client_datetime(raw)
    if isinstance(existing, datetime) and isinstance(parsed, datetime):
        same_tz = (existing.tzinfo is None) == (parsed.tzinfo is None)
        if same_tz and existing.replace(second=0, microsecond=0) == parsed.replace(second=0, microsecond=0):
            return existing
    return parsed


def normalize_billing_basis(raw, current):
    """'mrp' / 'PTR' / ... -> a valid stored choice; anything else keeps the bill's current basis."""
    candidate = str(raw).strip().upper() if raw else ''
    return candidate if candidate in VALID_BILLING_BASIS else current

def rebuild_customer_ledger(outlet_id: str, customer_id: str, from_date: date):
    """Recalculate running_balance for a customer from a specific date."""
    prev = LedgerEntry.objects.filter(
        outlet_id=outlet_id, 
        customer_id=customer_id, 
        date__lt=from_date
    ).order_by('-date', '-created_at').first()
    
    running = prev.running_balance if prev else Decimal('0')

    # One statement instead of one UPDATE per entry: balance = opening + cumulative (debit - credit) in date, then
    # creation order (the old loop's order; `id` only breaks exact ties).
    from django.db import connection
    table = connection.ops.quote_name(LedgerEntry._meta.db_table)
    with connection.cursor() as cur:
        cur.execute(f'''
            UPDATE {table} AS le
               SET running_balance = %s + w.cum
              FROM (SELECT id, SUM(debit - credit) OVER (ORDER BY date, created_at, id
                                                         ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW) AS cum
                      FROM {table}
                     WHERE outlet_id = %s AND customer_id = %s AND date >= %s) AS w
             WHERE le.id = w.id
        ''', [running, str(outlet_id), str(customer_id), from_date])

# ─── Who may modify a bill, and how ─────────────────────────────────────────────────────────
# ONE place decides this. The modification-options endpoint, POST /revise/ and PUT /sales/<id>/ all
# call it, so what the UI is offered is what the API will accept. (They used to carry separate copies:
# `standard_correction` had no permission check at all, and PUT skipped the per-action rights, so any
# user with the generic "can edit sales" flag could rewrite a paid bill.)

REVISION_ACTION_FLAGS = {
    'direct_revise': 'can_modify_draft_bill',
    'commercial_correction': 'can_modify_unpaid_bill',
    'paid_bill_correction': 'can_modify_paid_bill',
    'return_aware_correction': 'can_modify_bill_with_return',
    'header_correction': 'can_correct_header_fields',
    'cancel_and_reissue': 'can_cancel_and_reissue_bill',
}
LEGACY_GENERIC_ACTION = 'standard_correction'


class RevisionNotAllowed(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def infer_revision_action(invoice: SaleInvoice) -> str:
    """The specific action a generic edit (PUT, or `standard_correction`) amounts to for this bill's state."""
    if invoice.returns.exists():
        return 'return_aware_correction'
    if invoice.amount_paid > 0:
        return 'paid_bill_correction'
    return 'commercial_correction'


def effective_revision_action(invoice: SaleInvoice, action: str = None) -> str:
    if not action or action == LEGACY_GENERIC_ACTION:
        return infer_revision_action(invoice)
    return action


def check_revision_allowed(user, invoice: SaleInvoice, action: str = None) -> str:
    """
    Does `user` hold the right for this kind of change to this bill? Returns the effective action,
    or raises RevisionNotAllowed(message, http_status). A generic edit needs the right for the specific
    action it amounts to (a paid bill needs the "modify paid bill" right, and so on).
    """
    from apps.core.permissions import has_bill_revision_permission
    effective = effective_revision_action(invoice, action)
    flag = REVISION_ACTION_FLAGS.get(effective)
    if flag is None:
        raise RevisionNotAllowed('Invalid revisionAction.', 400)
    if not has_bill_revision_permission(user, flag):
        raise RevisionNotAllowed(f'Permission denied: Missing {flag}.', 403)
    if effective == 'direct_revise' and invoice.amount_paid > 0:
        raise RevisionNotAllowed('Cannot direct revise a paid bill.', 400)
    if effective == 'commercial_correction' and invoice.amount_paid > 0:
        raise RevisionNotAllowed('Cannot commercially correct a paid bill.', 400)
    return effective


def _edit_parties(new_customer, payload: dict, invoice: SaleInvoice, sale_type: str = 'RETAIL'):
    """
    (account_to_bill, patient) for an edit. Picking a family member bills their account; an edit that names no patient keeps
    the bill's existing one while it stays on the same account.
    """
    if new_customer is None:
        return None, None
    if sale_type == 'WHOLESALE':
        return new_customer.financial_customer, None        # one party, no family patient
    from apps.accounts.family_accounts import resolve_bill_parties, FamilyAccountError
    patient_id = payload.get('patientId') if 'patientId' in payload else None
    if 'patientId' not in payload and invoice.patient_id and invoice.customer_id == new_customer.financial_customer.pk:
        patient_id = invoice.patient_id
    try:
        return resolve_bill_parties(new_customer, patient_id)
    except FamilyAccountError as err:
        raise SaleServiceError(str(err))


def _edit_walk_in_name(new_customer, payload: dict, invoice: SaleInvoice) -> str:
    """A name-only (non-valued) customer lives on the bill; it only applies while the bill has no customer profile."""
    if new_customer is not None:
        return ''
    if 'walkInName' in payload:
        return str(payload.get('walkInName') or '').strip()[:255]
    return invoice.walk_in_name


def _money(value) -> Decimal:
    try:
        return Decimal(str(value if value not in (None, '') else 0)).quantize(Decimal('0.01'))
    except Exception:
        return Decimal('0')


def _billed_account_id(raw):
    """The id of the account that would be billed for a customer id (or ledger id) from the client; family members map to their account."""
    import uuid as _uuid
    from apps.accounts.models import Customer as _Customer, Ledger as _Ledger
    try:
        key = _uuid.UUID(str(raw))
    except (ValueError, AttributeError, TypeError):
        return str(raw)
    customer = _Customer.objects.filter(pk=key).first()
    if customer is None:
        ledger = _Ledger.objects.select_related('linked_customer').filter(pk=key).first()
        customer = ledger.linked_customer if ledger else None
    return str(customer.financial_customer.pk) if customer else str(raw)


def check_correction_scope(user, invoice: SaleInvoice, payload: dict, action: str) -> None:
    """
    What is being CHANGED must also be allowed, not just the kind of edit. Beyond the action right
    (check_revision_allowed) three finer rights apply to anyone below admin:
      - can_correct_customer         changing who the bill is for
      - can_correct_quantities       changing, adding or removing item quantities
      - can_correct_rates_discounts  changing an item's rate / discount, or the whole-bill extra discount
    They were stored, editable and shown in the staff API but never checked anywhere.
    Raises RevisionNotAllowed(403). cancel_and_reissue makes a new bill, so it is not a correction of this one.
    """
    if action == 'cancel_and_reissue':
        return
    from apps.core.permissions import has_bill_revision_permission

    def need(flag, what):
        if not has_bill_revision_permission(user, flag):
            raise RevisionNotAllowed(f'Permission denied: Missing {flag} (needed to change {what}).', 403)

    cust_key = 'customerId' if 'customerId' in payload else ('customer_id' if 'customer_id' in payload else None)
    if cust_key is not None:
        new_customer = payload.get(cust_key) or None
        old_customer = str(invoice.customer_id) if invoice.customer_id else None
        new_account = _billed_account_id(new_customer) if new_customer else None
        if new_account != old_customer:
            need('can_correct_customer', 'the customer')
    if 'patientId' in payload:
        new_patient = str(payload.get('patientId')) if payload.get('patientId') else None
        old_patient = str(invoice.patient_id) if invoice.patient_id else None
        if new_patient != old_patient:
            need('can_correct_customer', 'who the bill is for')
    if action == 'header_correction':
        return      # a header correction never touches the item lines

    old = {}
    for it in invoice.items.all():
        slot = old.setdefault(str(it.batch_id), {'qty': 0, 'prices': set()})
        slot['qty'] += (it.qty_strips or 0) * (it.pack_size or 1) + (it.qty_loose or 0)
        slot['prices'].add((_money(it.rate), _money(it.discount_pct)))
    new = {}
    for it in payload.get('items') or []:
        slot = new.setdefault(str(it.get('batchId') or it.get('batch_id')), {'strips': 0, 'loose': 0, 'prices': set()})
        slot['strips'] += int(it.get('qtyStrips') or 0)
        slot['loose'] += int(it.get('qtyLoose') or 0)
        slot['prices'].add((_money(it.get('rate')), _money(it.get('discountPct'))))

    pack = {str(i.batch_id): (i.pack_size or 1) for i in invoice.items.all()}
    qty_changed = set(old) != set(new) or any(
        old[b]['qty'] != new[b]['strips'] * pack.get(b, 1) + new[b]['loose'] for b in old if b in new)
    if qty_changed:
        need('can_correct_quantities', 'item quantities')
    price_changed = any(old[b]['prices'] != new[b]['prices'] for b in old if b in new)
    if _bill_discount_changed(invoice, payload):
        price_changed = True
    if price_changed:
        need('can_correct_rates_discounts', 'rates or discounts')


def _bill_discount_changed(invoice: SaleInvoice, payload: dict) -> bool:
    """
    Does this edit change the whole-bill discount?

    A percentage discount: when the percentage differs. A rupee discount is the same discount while the rupees are the
    same: its percentage moves whenever quantities do. The percentage sent must then still be the one those rupees make of
    the lines sent, so that nothing more can be given away under an unchanged rupee figure.
    """
    pct_sent = 'extraDiscountPct' in payload
    if 'extraDiscountRupees' in payload:
        rupees = bill_discount_rupees(payload.get('extraDiscountRupees'))
        if rupees != invoice.extra_discount_rupees:      # other rupees, or switched between rupees and percentage
            return True
        if rupees is not None:
            if not pct_sent:
                return False
            # compared in money (a paisa is a large percentage of a tiny bill); rupees above the bill give the whole bill
            total = _lines_before_bill_discount(invoice, payload)
            given_by_pct = Decimal(str(payload.get('extraDiscountPct') or 0)) * total / 100
            return abs(given_by_pct - min(rupees, total)) > max(Decimal('0.05'), total / 10000)
    return pct_sent and _money(payload.get('extraDiscountPct')) != _money(invoice.extra_discount_pct)


def _lines_before_bill_discount(invoice: SaleInvoice, payload: dict) -> Decimal:
    """What the lines sent add up to before the bill discount."""
    rows = payload.get('items') or []
    ids = [str(r.get('batchId') or r.get('batch_id')) for r in rows if r.get('batchId') or r.get('batch_id')]
    packs = {str(pk): size or 1 for pk, size in Batch.objects.filter(id__in=ids, outlet_id=invoice.outlet_id).values_list('id', 'pack_size')}
    packs.update({str(i.batch_id): i.pack_size or 1 for i in invoice.items.all()})   # a billed line keeps its own pack size
    total = Decimal('0')
    for r in rows:
        pack = Decimal(str(packs.get(str(r.get('batchId') or r.get('batch_id')), 1)))
        qty = Decimal(str(r.get('qtyStrips') or 0)) + Decimal(str(r.get('qtyLoose') or 0)) / pack
        amount, _sent = line_amounts_before_bill_discount(
            r, r.get('rate') or 0, qty, Decimal(str(r.get('gstRate') or 0)), payload.get('saleType', invoice.sale_type))
        total += amount
    return total


def revision_state_block(invoice: SaleInvoice, action: str):
    """A message when the bill's STATE (returns, later payments) rules the action out, else None."""
    label = (action or '').replace('_', ' ')
    if invoice.returns.exists() and action not in ('return_aware_correction', 'header_correction'):
        return f'Cannot {label} a bill with returns.'
    if (hasattr(invoice, 'receipt_allocations') and invoice.receipt_allocations.exists()
            and action not in ('paid_bill_correction', 'header_correction')):
        return f'Cannot {label} a bill with later payments.'
    return None


def allowed_revision_actions(user, invoice: SaleInvoice) -> list:
    """The actions to OFFER for this bill: exactly those check_revision_allowed + revision_state_block accept."""
    paid = invoice.amount_paid > 0
    has_returns = invoice.returns.exists()
    offered = []
    for action in ('direct_revise', 'commercial_correction', 'paid_bill_correction',
                   'return_aware_correction', 'cancel_and_reissue', 'header_correction'):
        if action == 'paid_bill_correction' and not paid:
            continue
        if action == 'return_aware_correction' and not has_returns:
            continue
        try:
            check_revision_allowed(user, invoice, action)
        except RevisionNotAllowed:
            continue
        if revision_state_block(invoice, action):
            continue
        offered.append(action)
    return offered


def _undo_credit_effect(account: CreditAccount, tx: CreditTransaction) -> None:
    """
    Take back what one CreditTransaction did to its account. A 'debit' (credit given) raised outstanding and
    borrowed; a 'credit' (an advance / repayment recorded on the bill) LOWERED outstanding and raised repaid.
    The reversal subtracted for both types, so undoing a 'credit' moved the account the wrong way, by
    twice the amount.
    """
    if tx.type == 'debit':
        account.total_outstanding -= tx.amount
        account.total_borrowed -= tx.amount
    else:
        account.total_outstanding += tx.amount
        account.total_repaid -= tx.amount


def _add_customer_purchases(customer_id, delta: Decimal) -> None:
    """Atomic in the database (no read-modify-write), so two bills saved at once cannot lose an update."""
    from django.db.models import F
    Customer.objects.filter(pk=customer_id).update(total_purchases=F('total_purchases') + delta)


def get_sale_modification_constraints(invoice: SaleInvoice, action: str = None) -> Dict[str, Any]:
    """
    Returns a dictionary indicating if the invoice can be safely modified.
    {
        "can_edit": bool,
        "code": str,       # Reason code if blocked, None if can_edit
        "message": str     # Human readable reason
    }
    """
    # 1. Check for Returns
    if invoice.returns.exists() and action not in ['return_aware_correction', 'header_correction']:
        return {
            "can_edit": False,
            "code": "SALE_EDIT_BLOCKED_HAS_RETURN",
            "message": "This invoice has one or more sales returns linked to it and cannot be edited directly. Use the correction workflow."
        }
        
    # 2. Check for Later Payments / Allocations
    if hasattr(invoice, 'receipt_allocations') and invoice.receipt_allocations.exists() and action not in ['header_correction', 'paid_bill_correction']:
        return {
            "can_edit": False,
            "code": "SALE_EDIT_BLOCKED_LATER_PAYMENT",
            "message": "This invoice has later payments recorded and cannot be edited directly."
        }

    # 3. Check for fully paid credit sales
    if invoice.credit_given > 0 and invoice.amount_due <= 0 and action not in ['header_correction', 'paid_bill_correction']:
        return {
            "can_edit": False,
            "code": "SALE_EDIT_BLOCKED_FULLY_PAID",
            "message": "This invoice is fully paid and cannot be edited directly."
        }

        
    return {
        "can_edit": True,
        "code": None,
        "message": None
    }

@transaction.atomic
def cancel_invoice(sale_id: str, updated_by_id: str, reason: str, expected_updated_at=None):
    from apps.inventory.models import StockLedger
    from apps.billing.models import SaleInvoice, CreditTransaction
    from apps.accounts.journal_service import reverse_journal
    from django.utils import timezone

    sale_invoice = SaleInvoice.objects.select_for_update().get(id=sale_id)
    check_not_stale(sale_invoice, expected_updated_at)
    outlet = sale_invoice.outlet
    
    if sale_invoice.is_cancelled:
        raise SaleServiceError("Invoice is already cancelled.")

    if sale_invoice.irn_status == 'GENERATED':
        if not sale_invoice.is_irn_cancelable:
            from rest_framework.exceptions import ValidationError
            raise ValidationError("Cannot cancel an e-Invoice after 24 hours of generation. You must issue a Sales Return / Credit Note.")
        from apps.integrations.sandbox.einvoice import cancel_einvoice
        cancel_einvoice(sale_invoice, reason="2", remark="Cancelled by user")

    # Revert stock
    StockLedger.objects.filter(
        outlet=outlet,
        voucher_number=sale_invoice.invoice_no,
        txn_type='SALE_OUT'
    ).delete()

    old_items = sale_invoice.items.all()
    for old_item in old_items:
        batch = old_item.batch
        batch.qty_strips += old_item.qty_strips
        batch.qty_loose += old_item.qty_loose
        if batch.pack_size:
            while batch.qty_loose >= batch.pack_size:
                batch.qty_strips += 1
                batch.qty_loose -= batch.pack_size
        batch.save(update_fields=['qty_strips', 'qty_loose'])
        # NOTE: DO NOT delete old_item for cancellation

    # Revert accounting
    old_customer = sale_invoice.customer
    if old_customer:
        _add_customer_purchases(old_customer.pk, -sale_invoice.grand_total)

    # Reverse JournalEntry
    reverse_journal(
        source_type='SALE',
        source_id=str(sale_invoice.id),
        outlet_id=str(outlet.id),
        narration_prefix=f"CANCELLATION REVERSAL OF"
    )

    # Reverse CreditTransactions
    old_credit_txs = list(CreditTransaction.objects.filter(invoice=sale_invoice))
    for tx in old_credit_txs:
        account = CreditAccount.objects.select_for_update().get(pk=tx.credit_account_id)
        _undo_credit_effect(account, tx)
        account.save(update_fields=['total_outstanding', 'total_borrowed', 'total_repaid'])
        CreditTransaction.objects.create(
            credit_account=account,
            customer=account.customer,
            type='credit' if tx.type == 'debit' else 'debit',
            amount=tx.amount,
            description=f"Reversal due to invoice cancellation: {sale_invoice.invoice_no}",
            recorded_by_id=updated_by_id,
            balance_after=account.total_outstanding
        )

    # Mark as cancelled
    sale_invoice.is_cancelled = True
    sale_invoice.cancellation_reason = reason
    sale_invoice.cancelled_at = timezone.now()
    sale_invoice.cancelled_by_id = updated_by_id
    sale_invoice.save(update_fields=['is_cancelled', 'cancellation_reason', 'cancelled_at', 'cancelled_by', 'updated_at'])

@transaction.atomic
def atomic_sale_update(sale_id: str, payload: Dict[str, Any], outlet_id: str, updated_by_id: str) -> SaleInvoice:
    try:
        # Step 1: Validate and get SaleInvoice
        outlet = Outlet.objects.get(id=outlet_id)
        landing_cost_include_gst = bool(getattr(getattr(outlet, 'settings', None), 'landing_cost_include_gst', False))

        # FIX: Establish the current accounting date for all financial ledger entries
        current_accounting_date = datetime.now().date()
        try:
            sale_invoice = SaleInvoice.objects.select_for_update().get(id=sale_id, outlet=outlet)
        except SaleInvoice.DoesNotExist:
            raise SaleServiceError(f"Sale {sale_id} not found")
        
        revision_action = payload.get('revisionAction')

        check_not_stale(sale_invoice, payload.get('expectedUpdatedAt'))

        # Enforce edit constraints
        constraints = get_sale_modification_constraints(sale_invoice, action=revision_action)
        if not constraints["can_edit"]:
            raise SaleServiceError(constraints["message"])
        
        # Determine Billed By
        try:
            billed_by = Staff.objects.get(id=updated_by_id)
        except Staff.DoesNotExist:
            billed_by = None

        # What the bill was taxed as before this edit. An edit keeps it unless the customer changes.
        old_account_id = sale_invoice.customer_id
        old_interstate = bill_is_interstate(sale_invoice)
        old_pos = sale_invoice.place_of_supply

        items_data = payload.get('items', [])
        schedule_h_data = payload.get('scheduleHData')
        client_grand_total = Decimal(str(payload.get('grandTotal', 0)))
        extra_discount_pct = Decimal(str(payload.get('extraDiscountPct', 0)))

        if revision_action == 'header_correction':
            # Header corrections ONLY update non-financial header fields.
            # They must NEVER touch stock, items, payments, or ledger entries.
            # We validate the client is not sneaking in financial changes.
            if abs(client_grand_total - sale_invoice.grand_total) > Decimal('0.01') and client_grand_total != Decimal('0'):
                raise SaleServiceError(
                    f"You cannot modify the grand total during a Header Correction. "
                    f"(Client Total: {client_grand_total}, DB Total: {sale_invoice.grand_total})"
                )

            # Resolve customer/doctor from payload (allowed header changes)
            party_ledger_id = payload.get('partyLedgerId')
            customer_id = payload.get('customerId')
            doctor_id = payload.get('doctorId')

            new_customer = sale_invoice.customer  # default: keep existing
            if party_ledger_id:
                try:
                    party_ledger = Ledger.objects.select_related('linked_customer').get(id=party_ledger_id, outlet=outlet)
                    if party_ledger.linked_customer:
                        new_customer = party_ledger.linked_customer
                except Ledger.DoesNotExist:
                    raise SaleServiceError(f"Ledger {party_ledger_id} not found")
            elif customer_id:
                try:
                    new_customer = Customer.objects.get(id=customer_id, outlet=outlet)
                except Customer.DoesNotExist:
                    raise SaleServiceError(f"Customer {customer_id} not found")

            new_customer, new_patient = _edit_parties(new_customer, payload, sale_invoice, payload.get('saleType', sale_invoice.sale_type))

            from apps.accounts.models import Doctor
            new_doctor = sale_invoice.doctor  # default: keep existing
            if doctor_id:
                try:
                    new_doctor = Doctor.objects.get(id=doctor_id, outlet=outlet)
                except Doctor.DoesNotExist:
                    raise SaleServiceError(f"Doctor {doctor_id} not found")

            # Parse invoice_date if provided
            new_invoice_date = resolve_edited_invoice_date(payload.get('invoiceDate'), sale_invoice.invoice_date)

            # Apply ONLY header field updates — no stock, no payments, no items
            sale_invoice.customer = new_customer
            sale_invoice.patient = new_patient
            sale_invoice.walk_in_name = _edit_walk_in_name(new_customer, payload, sale_invoice)
            sale_invoice.doctor = new_doctor
            sale_invoice.invoice_date = new_invoice_date
            # billed_by is WHO BILLED the sale; an edit must not reassign it to whoever edited (the editor is
            # recorded in the revision). Only a bill that has no biller yet takes the editor.
            if sale_invoice.billed_by_id is None:
                sale_invoice.billed_by = billed_by
            sale_invoice.sale_type = payload.get('saleType', sale_invoice.sale_type)
            sale_invoice.billing_basis = normalize_billing_basis(payload.get('billingBasis'), sale_invoice.billing_basis)
            sale_invoice.save(update_fields=['customer', 'patient', 'walk_in_name', 'doctor', 'invoice_date', 'billed_by', 'sale_type', 'billing_basis', 'updated_at'])

            return sale_invoice

        # Enforce max discount
        if billed_by:
            staff_max_discount = billed_by.max_discount
            for item_data in items_data:
                item_disc = Decimal(str(item_data.get('discountPct', 0)))
                if item_disc > staff_max_discount:
                    raise SaleServiceError(f"Discount {item_disc}% exceeds your maximum allowed discount of {staff_max_discount}%")

        # Parse invoice_date early — it is needed in Step 6 (stock ledger posting)
        # Frontend may not send invoiceDate on edit; fall back to the existing invoice date
        raw_invoice_date = payload.get('invoiceDate')
        if raw_invoice_date:
            invoice_date = resolve_edited_invoice_date(raw_invoice_date, sale_invoice.invoice_date)
        else:
            existing_dt = sale_invoice.invoice_date
            invoice_date = existing_dt if isinstance(existing_dt, datetime) else datetime.combine(existing_dt, datetime.min.time())
        invoice_d = invoice_date.date()

        # Validate payments
        payments_data_raw = payload.get('payments', [])
        parsed_payments = []
        cash_paid_val = Decimal('0')
        upi_paid_val = Decimal('0')
        card_paid_val = Decimal('0')
        credit_given_val = Decimal('0')

        if payments_data_raw and isinstance(payments_data_raw, list) and len(payments_data_raw) > 0:
            for p in payments_data_raw:
                p_amt = Decimal(str(p.get('amount', 0)))
                if p_amt <= Decimal('0'):
                    continue
                p_method = str(p.get('method') or 'cash').lower()
                if p_method == 'cash':
                    cash_paid_val += p_amt
                elif p_method == 'upi':
                    upi_paid_val += p_amt
                elif p_method == 'card':
                    card_paid_val += p_amt
                elif p_method == 'credit':
                    credit_given_val += p_amt

                parsed_payments.append({
                    'method': p_method,
                    'amount': p_amt,
                    'reference_no': p.get('referenceNo') or p.get('reference_no'),
                    'ledger_id': p.get('ledgerId') or p.get('ledger_id'),
                })
        else:
            cash_paid_val = Decimal(str(payload.get('cashPaid', 0)))
            upi_paid_val = Decimal(str(payload.get('upiPaid', 0)))
            card_paid_val = Decimal(str(payload.get('cardPaid', 0)))
            credit_given_val = Decimal(str(payload.get('creditGiven', 0)))
            payment_sum = cash_paid_val + upi_paid_val + card_paid_val + credit_given_val

            if payment_sum == Decimal('0') and client_grand_total > Decimal('0'):
                pm = str(payload.get('paymentMode', 'cash')).lower()
                if pm == 'cash':
                    cash_paid_val = client_grand_total
                elif pm == 'upi':
                    upi_paid_val = client_grand_total
                elif pm == 'card':
                    card_paid_val = client_grand_total
                elif pm == 'credit':
                    credit_given_val = client_grand_total

            if cash_paid_val > 0:
                parsed_payments.append({'method': 'cash', 'amount': cash_paid_val})
            if upi_paid_val > 0:
                parsed_payments.append({'method': 'upi', 'amount': upi_paid_val})
            if card_paid_val > 0:
                parsed_payments.append({'method': 'card', 'amount': card_paid_val})
            if credit_given_val > 0:
                parsed_payments.append({'method': 'credit', 'amount': credit_given_val})

        payment_sum = sum(p['amount'] for p in parsed_payments)
        if abs(payment_sum - client_grand_total) > Decimal('0.01'):
            if payment_sum > client_grand_total:
                # Handle overpayment
                customer_id_raw = payload.get('customerId')
                party_ledger_id_raw = payload.get('partyLedgerId')
                if not customer_id_raw and not party_ledger_id_raw and not sale_invoice.customer:
                    raise SaleServiceError("Cannot process overpayment for walk-in customer. Please select a customer to store the advance balance.")
                
                overpayment = payment_sum - client_grand_total
                credit_given_val -= overpayment
                for p in parsed_payments:
                    if p['method'] == 'credit':
                        p['amount'] -= overpayment
                        break
            else:
                raise SaleServiceError(f"Payment amounts ({payment_sum}) are less than grand total ({client_grand_total})")

        if len(parsed_payments) > 1 or payload.get('paymentMode') == 'split':
            resolved_payment_mode = 'split'
        elif len(parsed_payments) == 1:
            resolved_payment_mode = parsed_payments[0]['method']
        else:
            resolved_payment_mode = payload.get('paymentMode', 'cash')

        # Step 2: Validate Schedule H
        cart_items = schedule_cart_from_catalogue(items_data)   # the catalogue's schedule, not the client's label
        try:
            schedule_h_validate(cart_items, schedule_h_data)
        except Exception as e:
            raise SaleServiceError(str(e))

        # Step 3: Identify new Customer and Doctor
        party_ledger_id = payload.get('partyLedgerId')
        customer_id = payload.get('customerId')
        doctor_id = payload.get('doctorId')
        
        new_customer = None
        if party_ledger_id:
            try:
                party_ledger = Ledger.objects.select_related('linked_customer').get(id=party_ledger_id, outlet=outlet)
                if party_ledger.linked_customer:
                    new_customer = party_ledger.linked_customer
            except Ledger.DoesNotExist:
                raise SaleServiceError(f"Ledger {party_ledger_id} not found")
        elif customer_id:
            try:
                new_customer = Customer.objects.get(id=customer_id, outlet=outlet)
            except Customer.DoesNotExist:
                raise SaleServiceError(f"Customer {customer_id} not found")

        new_customer, new_patient = _edit_parties(new_customer, payload, sale_invoice, payload.get('saleType', sale_invoice.sale_type))

        from apps.accounts.models import Doctor
        new_doctor = None
        if doctor_id:
            try:
                new_doctor = Doctor.objects.get(id=doctor_id, outlet=outlet)
            except Doctor.DoesNotExist:
                raise SaleServiceError(f"Doctor {doctor_id} not found")

        # Step 4: Revert old items and restore Batch stock
        from apps.inventory.models import StockLedger
        StockLedger.objects.filter(
            outlet=outlet,
            voucher_number=sale_invoice.invoice_no,
            txn_type='SALE_OUT'
        ).delete()
        batches_to_rebuild = set()

        old_items = list(sale_invoice.items.all())
        existing_items_by_batch = {str(item.batch_id): item for item in old_items}
        matched_old_item_ids = set()

        # PRE-LOCK: Lock all batches (old and new) in sorted order to prevent deadlocks
        old_batch_ids = [str(item.batch_id) for item in old_items if item.batch_id]
        new_batch_ids = [str(item.get('batchId')) for item in items_data if item.get('batchId')]
        all_batch_ids = list(set(old_batch_ids + new_batch_ids))
        if all_batch_ids:
            list(Batch.objects.select_for_update().filter(id__in=all_batch_ids, outlet=outlet).order_by('id'))

        for old_item in old_items:
            batch = old_item.batch
            batches_to_rebuild.add(batch.pk)
            batch.qty_strips += old_item.qty_strips
            batch.qty_loose += old_item.qty_loose
            # Use batch.pack_size (frozen at purchase time) when restoring stock,
            # NOT batch.product.pack_size which changes when master item is edited.
            if batch.pack_size:
                while batch.qty_loose >= batch.pack_size:
                    batch.qty_strips += 1
                    batch.qty_loose -= batch.pack_size
            batch.save(update_fields=['qty_strips', 'qty_loose'])
            # Do NOT delete old_item here, we will update or delete in Step 6

        # Step 5: Revert old accounting
        old_customer = sale_invoice.customer
        old_invoice_date = sale_invoice.invoice_date
        if isinstance(old_invoice_date, datetime):
            old_invoice_date = old_invoice_date.date()
            
        if old_customer:
            _add_customer_purchases(old_customer.pk, -sale_invoice.grand_total)

        # Reverse CreditTransaction
        old_credit_txs = list(CreditTransaction.objects.filter(invoice=sale_invoice))
        for tx in old_credit_txs:
            account = CreditAccount.objects.select_for_update().get(pk=tx.credit_account_id)
            _undo_credit_effect(account, tx)
            account.save(update_fields=['total_outstanding', 'total_borrowed', 'total_repaid'])
            tx.delete()

        # Reverse JournalEntry
        old_jes = JournalEntry.objects.filter(outlet=outlet, source_type='SALE', source_id=sale_invoice.id)
        for old_je in old_jes:
            for line in old_je.lines.all():
                LedgerService.update_balance(line.ledger.id, debit=line.credit_amount, credit=line.debit_amount)
            old_je.delete()

        # Step 6: Create or Update items and deduct stock
        sale_items = []
        for item_data in items_data:
            batch_id = item_data.get('batchId')
            product_id = item_data.get('productId')
            qty_strips_needed = item_data.get('qtyStrips', 0)
            qty_loose_needed = item_data.get('qtyLoose', 0)

            product = MasterProduct.objects.get(id=product_id)
            if batch_id:
                batch = Batch.objects.get(id=batch_id, outlet=outlet)
                # Use batch.pack_size (frozen at purchase time)
                batch_pack_size = batch.pack_size or 1
                total_loose_needed = (qty_strips_needed * batch_pack_size) + qty_loose_needed
                total_loose_available = (batch.qty_strips * batch_pack_size) + batch.qty_loose
                if total_loose_available < total_loose_needed:
                    raise SaleServiceError(f"Insufficient stock in batch {batch.batch_no}")
                batch_allocations = [{'batch': batch, 'qty_to_deduct': qty_strips_needed, 'loose_to_deduct': qty_loose_needed}]
            else:
                try:
                    batch_allocations = fefo_batch_select(str(outlet.id), str(product.id), qty_strips_needed)
                except Exception as e:
                    raise SaleServiceError(str(e))
                
            # Resolve the row's money once (deriving anything the client omitted), then apportion it
            # across the batches FEFO may have used so the parts add back to the line total.
            row_amounts = resolve_item_amounts(
                item_data, getattr(product, 'gst_rate', 0),
                pack_size=batch_allocations[0]['batch'].pack_size,
                sale_type=payload.get('saleType', sale_invoice.sale_type),
            )
            alloc_amounts = split_amounts(row_amounts, [
                Decimal(str(a.get('qty_to_deduct', 0))) + Decimal(str(a.get('loose_to_deduct', 0))) / Decimal(str(a['batch'].pack_size or 1))
                for a in batch_allocations
            ])

            for alloc_idx, batch_alloc in enumerate(batch_allocations):
                amounts = alloc_amounts[alloc_idx]
                batch = batch_alloc['batch']
                qty_to_deduct = batch_alloc.get('qty_to_deduct', 0)
                loose_to_deduct = batch_alloc.get('loose_to_deduct', 0)
                
                # Enforce return constraints
                existing_item = existing_items_by_batch.get(str(batch.id))
                if existing_item:
                    pack_size = existing_item.pack_size or 1
                    total_loose_new = (qty_to_deduct * pack_size) + loose_to_deduct
                    if total_loose_new < existing_item.qty_returned:
                        raise SaleServiceError(f"Cannot reduce quantity of {existing_item.product_name} below already returned quantity ({existing_item.qty_returned} units)")

                batch.qty_strips -= qty_to_deduct
                batch.qty_loose -= loose_to_deduct
                while batch.qty_loose < 0:
                    batch.qty_strips -= 1
                    batch.qty_loose += (batch.pack_size or 1)
                batch.save()

                proposed_rate = Decimal(str(item_data.get('rate', batch.mrp)))
                pricing_check = validate_sale_price(proposed_rate, batch, str(outlet.id))
                if pricing_check.get('block'):
                    raise SaleServiceError(pricing_check['message'])

                # Loss-sale guard: a revision must not do what the create path forbids (selling a
                # line below its cost floor). Previously only the MRP ceiling was checked here, so a
                # bill could be revised to a loss after being legally created.
                floor = line_cost_floor(
                    batch, payload.get('saleType', sale_invoice.sale_type), qty_to_deduct, loose_to_deduct,
                    amounts['gst_rate'], landing_cost_include_gst,
                )
                if floor['line_floor'] > 0 and amounts['total'] < floor['line_floor'] - Decimal('0.005'):
                    raise SaleServiceError(
                        f"Loss Sale Prevented: Cannot sell {product.name} below its {floor['label']} "
                        f"of ₹{floor['cost_floor']:.2f}."
                    )

                if existing_item:
                    existing_item.qty_strips = qty_to_deduct
                    existing_item.qty_loose = loose_to_deduct
                    existing_item.rate = proposed_rate
                    existing_item.discount_pct = Decimal(str(item_data.get('discountPct', 0)))
                    existing_item.gst_rate = amounts['gst_rate']
                    existing_item.hsn_code = existing_item.hsn_code or (product.hsn_code or '').strip() or None
                    existing_item.taxable_amount = amounts['taxable']
                    existing_item.gst_amount = amounts['gst']
                    existing_item.total_amount = amounts['total']
                    existing_item.sale_mode = item_data.get('saleMode', 'strip')
                    existing_item.save()
                    sale_items.append(existing_item)
                    matched_old_item_ids.add(existing_item.id)
                    sale_item = existing_item
                else:
                    sale_item = SaleItem.objects.create(
                        invoice=sale_invoice,
                        batch=batch,
                        product_name=product.name,
                        composition=product.composition,
                        # Snapshot pack_size/pack_unit from batch (frozen at purchase time)
                        pack_size=batch.pack_size,
                        pack_unit=batch.pack_unit,
                        schedule_type=product.schedule_type,
                        batch_no=batch.batch_no,
                        expiry_date=batch.expiry_date,
                        mrp=batch.mrp,
                        sale_rate=batch.mrp,
                        rate=proposed_rate,
                        qty_strips=qty_to_deduct,
                        qty_loose=loose_to_deduct, # Fix: Use loose_to_deduct
                        sale_mode=item_data.get('saleMode', 'strip'),
                        discount_pct=Decimal(str(item_data.get('discountPct', 0))),
                        gst_rate=amounts['gst_rate'],
                        hsn_code=(product.hsn_code or '').strip() or None,
                        taxable_amount=amounts['taxable'],
                        gst_amount=amounts['gst'],
                        total_amount=amounts['total'],
                    )
                    sale_items.append(sale_item)

                if product.schedule_type in ['G', 'H', 'H1', 'X', 'C', 'Narcotic']:
                    ScheduleHRegister.objects.update_or_create(
                        sale_item=sale_item,
                        defaults={
                            'patient_name': schedule_h_data.get('patientName') if schedule_h_data else None,
                            'patient_age': schedule_h_data.get('patientAge') if schedule_h_data else 0,
                            'patient_address': schedule_h_data.get('patientAddress') if schedule_h_data else '',
                            'doctor_name': schedule_h_data.get('doctorName') if schedule_h_data else None,
                            'doctor_reg_no': schedule_h_data.get('doctorRegNo') if schedule_h_data else '',
                            'prescription_no': schedule_h_data.get('prescriptionNo') or '' if schedule_h_data else '',
                        }
                    )

                from apps.inventory.services import post_stock_ledger_entry
                pack_size_dec = Decimal(str(batch.pack_size)) if batch.pack_size else Decimal('1')
                qty_out = Decimal(str(qty_to_deduct)) + (Decimal(str(loose_to_deduct)) / pack_size_dec if loose_to_deduct else Decimal('0'))
                
                post_stock_ledger_entry(
                    outlet=outlet,
                    product=product,
                    batch=batch,
                    txn_type='SALE_OUT',
                    txn_date=invoice_date.date() if isinstance(invoice_date, datetime) else invoice_date,
                    voucher_type='Sale Invoice',
                    voucher_number=sale_invoice.invoice_no,
                    party_name=new_customer.name if new_customer else 'Walk-in',
                    qty_in=Decimal('0'),
                    qty_out=qty_out,
                    rate=proposed_rate,
                    source_object=sale_item,
                )
                batches_to_rebuild.add(batch.pk)

        # Step 6.5: Cleanup unmatched old items
        for old_item in old_items:
            if old_item.id not in matched_old_item_ids:
                if old_item.qty_returned > 0:
                    raise SaleServiceError(f"Cannot remove {old_item.product_name} because {old_item.qty_returned} units have been returned.")
                old_item.delete()

        # Step 7: Update SaleInvoice
        # (invoice_date and invoice_d already parsed at the top of this function)
        sale_invoice.customer = new_customer
        sale_invoice.patient = new_patient
        sale_invoice.walk_in_name = _edit_walk_in_name(new_customer, payload, sale_invoice)
        sale_invoice.doctor = new_doctor
        sale_invoice.invoice_date = invoice_date
        sale_invoice.subtotal = Decimal(str(payload.get('subtotal', 0)))
        sale_invoice.discount_amount = Decimal(str(payload.get('discountAmount', 0)))
        sale_invoice.extra_discount_pct = extra_discount_pct
        sale_invoice.extra_discount_rupees = bill_discount_rupees(payload.get('extraDiscountRupees'))
        sale_invoice.payment_mode = payload.get('paymentMode', 'cash')
        sale_invoice.cash_paid = cash_paid_val
        sale_invoice.upi_paid = upi_paid_val
        sale_invoice.card_paid = card_paid_val
        sale_invoice.credit_given = credit_given_val
        sale_invoice.amount_paid = cash_paid_val + upi_paid_val + card_paid_val
        sale_invoice.amount_due = max(Decimal('0'), client_grand_total - sale_invoice.amount_paid)
        sale_invoice.grand_total = client_grand_total
        if sale_invoice.billed_by_id is None:   # see header correction: the original biller is kept
            sale_invoice.billed_by = billed_by
        sale_invoice.sale_type = payload.get('saleType', sale_invoice.sale_type)
        sale_invoice.billing_basis = normalize_billing_basis(payload.get('billingBasis'), sale_invoice.billing_basis)
        if 'prescriptionNo' in payload:
            sale_invoice.prescription_no = payload.get('prescriptionNo')

        from apps.billing.prescription_service import apply_prescription_image
        apply_prescription_image(
            outlet,
            payload,
            sale_invoice=sale_invoice,
            uploaded_by=billed_by,
        )

        # Step 8: Strict Boundary Validation & Payload Aggregation
        server_taxable = Decimal('0')
        server_cgst = Decimal('0')
        server_sgst = Decimal('0')
        server_igst = Decimal('0')
        max_gst_rate = Decimal('0')
        computed_item_total = Decimal('0')

        # the same bill to the same customer keeps its tax type; a new customer is decided afresh
        if (new_customer.pk if new_customer else None) == old_account_id:
            is_interstate, place_of_supply = old_interstate, old_pos
        else:
            supply = decide_supply(outlet, new_customer)
            is_interstate, place_of_supply = supply.interstate, supply.pos or None

        for si in sale_items:
            # 1. Trust but verify the frontend's item-level math
            item_taxable = si.taxable_amount
            item_gst = si.gst_amount
            item_total = si.total_amount
            
            # 2. Security Check 1: Ensure row-level math isn't tampered with (Taxable + GST must = Total)
            if abs((item_taxable + item_gst) - item_total) > Decimal('0.05'):
                raise SaleServiceError(f"Security Block: Math mismatch for {si.product_name}. Taxable ({item_taxable}) + GST ({item_gst}) != Total ({item_total}).")

            # 3. The split must be the one the line's rate gives: a line sent as taxable = total, GST = 0 passed the
            # check above and saved a taxed sale with no tax. A split that agrees (to the paisa rounding) is kept.
            expected_taxable = (item_total * 100 / (100 + si.gst_rate)).quantize(Decimal('0.01'))
            if abs(item_taxable - expected_taxable) > Decimal('0.02'):
                item_taxable, item_gst = expected_taxable, item_total - expected_taxable
                si.taxable_amount, si.gst_amount = item_taxable, item_gst

            # 4. Aggregate totals securely based on validated rows
            server_taxable += item_taxable
            
            # CGST/SGST or IGST, on the line as well as the header (an edit used to turn IGST into CGST + SGST
            # and leave the lines' own split stale, or zero on a newly added line)
            item_cgst, item_sgst, item_igst = split_tax(item_gst, is_interstate)
            si.cgst_amount, si.sgst_amount, si.igst_amount = item_cgst, item_sgst, item_igst

            server_cgst += item_cgst
            server_sgst += item_sgst
            server_igst += item_igst
            computed_item_total += item_total
            
            if si.gst_rate > max_gst_rate:
                max_gst_rate = si.gst_rate

        # 4. Security Check 2: Invoice-Level Integrity Check
        # Ensure the sum of all item totals matches the client's requested Grand Total
        server_round_off = client_grand_total - computed_item_total

        # Block massive round-off manipulation (e.g. attempting to bypass payment by lowering the grand total maliciously)
        if abs(server_round_off) > MAX_ROUND_OFF:
            raise SaleServiceError(f"Security Block: Invalid Round Off (₹{server_round_off}). Sum of items does not match Grand Total.")

        # 5. Apply validated totals to the invoice header
        sale_invoice.taxable_amount = server_taxable
        sale_invoice.cgst_amount = server_cgst
        sale_invoice.sgst_amount = server_sgst
        sale_invoice.igst_amount = server_igst
        sale_invoice.cgst, sale_invoice.sgst, sale_invoice.igst = header_rates(max_gst_rate, is_interstate)
        sale_invoice.is_interstate = is_interstate
        sale_invoice.place_of_supply = place_of_supply
        sale_invoice.round_off = server_round_off
        if sale_items:
            SaleItem.objects.bulk_update(
                sale_items, ['taxable_amount', 'gst_amount', 'cgst_amount', 'sgst_amount', 'igst_amount'])
        sale_invoice.save()

        # Recreate InvoicePayment child records to match updated invoice
        InvoicePayment.objects.filter(invoice=sale_invoice).delete()
        for p in parsed_payments:
            InvoicePayment.objects.create(
                outlet=outlet,
                invoice=sale_invoice,
                method=p['method'],
                amount=p['amount'],
                reference_no=p.get('reference_no'),
                ledger_id=p.get('ledger_id'),
            )

        # Step 9: Credit Transactions
        if credit_given_val != 0 and new_customer:
            credit_account, _ = CreditAccount.objects.get_or_create(outlet=outlet, customer=new_customer)
            credit_account = CreditAccount.objects.select_for_update().get(pk=credit_account.pk)
            credit_account.total_outstanding += credit_given_val
            if credit_given_val > 0:
                credit_account.total_borrowed += credit_given_val
            else:
                credit_account.total_repaid += abs(credit_given_val)
            credit_account.last_transaction_date = datetime.now()
            credit_account.save()

            CreditTransaction.objects.create(
                credit_account=credit_account,
                customer=new_customer,
                invoice=sale_invoice,
                type='debit' if credit_given_val > 0 else 'credit',
                amount=abs(credit_given_val),
                description=f"{'Sale' if credit_given_val > 0 else 'Adjustment'} on {sale_invoice.invoice_no}",
                balance_after=credit_account.total_outstanding,
                recorded_by=billed_by,
                # FIX: Post the credit adjustment to today's ledger, not backdated
                date=current_accounting_date,
            )

        # The customer's legacy ledger rows for this bill, and the earliest date their move can affect.
        # Running balances MUST be rebuilt from that date, not from today: the sale entry used to be moved to
        # today and balances rebuilt only from today, so entries dated in between still carried the OLD amount
        # and the sale was counted twice.
        sale_entry = LedgerEntry.objects.filter(outlet=outlet, entity_type='customer', entry_type='sale', reference_no=sale_invoice.invoice_no).first()
        receipt_entry = LedgerEntry.objects.filter(outlet=outlet, entity_type='customer', entry_type='receipt', reference_no=sale_invoice.invoice_no).first()
        earliest_affected = current_accounting_date
        for _e in (sale_entry, receipt_entry):
            if _e is not None and _e.date < earliest_affected:
                earliest_affected = _e.date

        if not new_customer and old_customer:
            # The bill became a walk-in sale: nothing may stay on the old customer's ledger.
            LedgerEntry.objects.filter(
                outlet=outlet, entity_type='customer', reference_no=sale_invoice.invoice_no, entry_type__in=['sale', 'receipt'],
            ).delete()
            rebuild_customer_ledger(str(outlet.id), str(old_customer.id), earliest_affected)

        if new_customer:
            _add_customer_purchases(new_customer.pk, sale_invoice.grand_total)

            # Ledger entries
            if sale_entry:
                LedgerEntry.objects.filter(pk=sale_entry.pk).update(
                    debit=sale_invoice.grand_total,
                    # FIX: Shift the modified balance to today's ledger
                    date=current_accounting_date,
                    customer=new_customer
                )
            else:
                last_ledger = LedgerEntry.objects.filter(outlet=outlet, customer=new_customer, date__lte=current_accounting_date).order_by('-date', '-created_at').first()
                running = (last_ledger.running_balance if last_ledger else Decimal('0')) + sale_invoice.grand_total
                LedgerEntry.objects.create(
                    outlet=outlet, entity_type='customer', customer=new_customer, 
                    date=current_accounting_date, # FIX: Use current date
                    entry_type='sale', reference_no=sale_invoice.invoice_no, debit=sale_invoice.grand_total, credit=Decimal('0'), running_balance=running
                )
            
            total_paid = sale_invoice.amount_paid

            if total_paid > Decimal('0'):
                if receipt_entry:
                    LedgerEntry.objects.filter(pk=receipt_entry.pk).update(
                        credit=total_paid, 
                        date=current_accounting_date, # FIX: Use current date
                        customer=new_customer
                    )
                else:
                    LedgerEntry.objects.create(
                        outlet=outlet, entity_type='customer', customer=new_customer, 
                        date=current_accounting_date, # FIX: Use current date
                        entry_type='receipt', reference_no=sale_invoice.invoice_no, debit=Decimal('0'), credit=total_paid, running_balance=Decimal('0')
                    )
            elif receipt_entry:
                LedgerEntry.objects.filter(pk=receipt_entry.pk).delete()

            rebuild_customer_ledger(str(outlet.id), str(new_customer.id), earliest_affected)
            if old_customer and old_customer.id != new_customer.id:
                rebuild_customer_ledger(str(outlet.id), str(old_customer.id), earliest_affected)

        # Clear cached relationships so post_sale_invoice reads fresh InvoicePayments
        if hasattr(sale_invoice, '_prefetched_objects_cache'):
            sale_invoice._prefetched_objects_cache.clear()

        # Post journal
        post_sale_invoice(sale_invoice)

        from apps.inventory.services import rebuild_stock_ledger
        for batch_id in batches_to_rebuild:
            rebuild_stock_ledger(batch_id, min(invoice_d, old_invoice_date if 'old_invoice_date' in locals() else invoice_d))

        touch(sale_invoice)
        return sale_invoice

    except SaleServiceError:
        raise
    except Exception as e:
        import traceback
        traceback.print_exc()
        raise SaleServiceError(f"Unexpected error: {str(e)}")
