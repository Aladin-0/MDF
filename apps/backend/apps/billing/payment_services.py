"""
Atomic services for Phase 2 Batch 1:
 - create_receipt_payment   (customer receipt with invoice allocation)
 - create_expense_entry     (operational expense + ledger)
 - create_sales_return      (stock reversal + optional credit-note ledger)
 - generate_return_number   (race-safe RTN-YYYY-XXXXXX generation)
"""
import logging
import re
from decimal import Decimal
from typing import Any, Dict

from django.db import transaction
from django.db.models import Sum
from django.core.exceptions import ValidationError
from datetime import datetime

from apps.billing.utils.return_tax import check_return_value, ReturnValueError
from apps.core.models import Outlet
from apps.accounts.models import Staff, Customer
from apps.billing.models import (
    SaleInvoice,
    SaleItem,
    LedgerEntry,
    ReceiptEntry,
    ReceiptAllocation,
    ExpenseEntry,
    SalesReturn,
    SalesReturnItem,
)
from apps.inventory.models import Batch
from apps.audit.services import log_activity

logger = logging.getLogger(__name__)


class ReceiptServiceError(Exception):
    pass


class ExpenseServiceError(Exception):
    pass


class ReturnServiceError(Exception):
    pass


def _last_ledger_balance(outlet, customer=None, distributor=None) -> Decimal:
    """Return the most-recent running_balance for a customer or distributor ledger."""
    qs = LedgerEntry.objects.filter(outlet=outlet)
    if customer:
        qs = qs.filter(customer=customer, entity_type='customer')
    elif distributor:
        qs = qs.filter(distributor=distributor, entity_type='distributor')
    entry = qs.order_by('-date', '-created_at').first()
    return entry.running_balance if entry else Decimal('0')


def generate_return_number(outlet) -> str:
    """
    Generate next RTN-YYYY-XXXXXX return number using SELECT FOR UPDATE.
    Must be called inside transaction.atomic().
    """
    current_year = datetime.now().year
    prefix = f"RTN-{current_year}-"

    # Lock returns for this outlet and year to prevent race conditions
    returns = (
        SalesReturn.objects
        .filter(outlet=outlet, return_no__startswith=prefix)
        .select_for_update(skip_locked=False)
    )

    max_seq = 0
    for r in returns:
        match = re.search(r'RTN-\d{4}-(\d+)', r.return_no)
        if match:
            seq_val = int(match.group(1))
            if seq_val > max_seq:
                max_seq = seq_val

    seq = max_seq + 1
    while SalesReturn.objects.filter(outlet=outlet, return_no=f"RTN-{current_year}-{seq:06d}").exists():
        seq += 1

    return f"RTN-{current_year}-{seq:06d}"


@transaction.atomic
def create_receipt_payment(payload: Dict[str, Any], outlet_id: str, created_by_id: str) -> ReceiptEntry:
    """
    Atomically record a customer receipt with bill-by-bill allocation.

    Steps:
    1. Validate outlet, customer, staff
    2. Validate sum(allocations) == totalAmount
    3. Validate each allocation <= saleInvoice.amount_due
    4. Create ReceiptEntry
    5. For each allocation: create ReceiptAllocation, update SaleInvoice.amount_paid += x,
       SaleInvoice.amount_due -= x
    6. Update Customer.outstanding -= totalAmount
    7. Create LedgerEntry (credit)
    """
    try:
        outlet = Outlet.objects.get(id=outlet_id)
    except Outlet.DoesNotExist:
        raise ReceiptServiceError(f"Outlet {outlet_id} not found")

    customer_id = payload.get('customerId')
    try:
        customer = Customer.objects.get(id=customer_id, outlet=outlet)
    except Customer.DoesNotExist:
        raise ReceiptServiceError(f"Customer {customer_id} not found")

    try:
        created_by = Staff.objects.get(id=created_by_id)
    except Staff.DoesNotExist:
        raise ReceiptServiceError(f"Staff {created_by_id} not found")

    total_amount = Decimal(str(payload['totalAmount']))
    allocations = payload.get('allocations', [])
    payment_date = datetime.fromisoformat(payload['date'].rstrip('Z').split('+')[0]).date()

    if not allocations:
        raise ReceiptServiceError("Receipt must have at least one allocation")

    # Validate allocations
    alloc_sum = Decimal('0')
    invoices_to_update = {}
    for alloc in allocations:
        inv_id = alloc.get('saleInvoiceId')
        alloc_amount = Decimal(str(alloc.get('allocatedAmount')))
        alloc_sum += alloc_amount

        try:
            invoice = SaleInvoice.objects.get(id=inv_id, outlet=outlet, customer=customer)
        except SaleInvoice.DoesNotExist:
            raise ReceiptServiceError(f"Sale invoice {inv_id} not found for this customer")

        if alloc_amount > invoice.amount_due:
            raise ReceiptServiceError(
                f"Overpayment for invoice {invoice.invoice_no}: "
                f"allocating ₹{alloc_amount}, outstanding is ₹{invoice.amount_due}"
            )
        invoices_to_update[str(inv_id)] = (invoice, alloc_amount)

    if abs(float(alloc_sum) - float(total_amount)) > 0.01:
        raise ReceiptServiceError(
            f"Allocation sum (₹{alloc_sum}) must equal receipt amount (₹{total_amount})"
        )

    # Create ReceiptEntry
    receipt = ReceiptEntry.objects.create(
        outlet=outlet,
        customer=customer,
        date=payment_date,
        total_amount=total_amount,
        payment_mode=payload.get('paymentMode'),
        reference_no=payload.get('referenceNo'),
        notes=payload.get('notes'),
        created_by=created_by,
    )

    # Create allocations + update invoices
    alloc_records = []
    for inv_id, (invoice, alloc_amount) in invoices_to_update.items():
        alloc_records.append(ReceiptAllocation(
            receipt=receipt,
            invoice=invoice,
            allocated_amount=alloc_amount,
        ))
        invoice.amount_paid = invoice.amount_paid + alloc_amount
        invoice.amount_due = invoice.amount_due - alloc_amount
        invoice.save(update_fields=['amount_paid', 'amount_due'])

    ReceiptAllocation.objects.bulk_create(alloc_records)

    # Update customer outstanding
    customer.outstanding = customer.outstanding - total_amount
    if customer.outstanding < Decimal('0'):
        customer.outstanding = Decimal('0')
    customer.save(update_fields=['outstanding'])

    # Create LedgerEntry
    prev_balance = _last_ledger_balance(outlet, customer=customer)
    LedgerEntry.objects.create(
        outlet=outlet,
        entity_type='customer',
        customer=customer,
        date=payment_date,
        entry_type='receipt',
        reference_no=str(receipt.id)[:20],
        description=f"Receipt from {customer.name}",
        debit=Decimal('0'),
        credit=total_amount,
        running_balance=prev_balance - total_amount,
    )

    logger.info(f"Receipt {receipt.id} created for customer {customer.name}: ₹{total_amount}")
    
    log_activity(
        action="CREATE",
        module="payments",
        entity_type="ReceiptEntry",
        entity_id=receipt.id,
        entity_label=customer.name,
        description=f"Recorded receipt of ₹{total_amount} from customer {customer.name}",
        user=created_by,
        outlet=outlet,
        code='payment.received', amount=total_amount,
    )

    return receipt


@transaction.atomic
def create_expense_entry(payload: Dict[str, Any], outlet_id: str, created_by_id: str) -> ExpenseEntry:
    """
    Atomically create an expense entry.
    If expense_head='other', customHead is required.
    """
    try:
        outlet = Outlet.objects.get(id=outlet_id)
    except Outlet.DoesNotExist:
        raise ExpenseServiceError(f"Outlet {outlet_id} not found")

    try:
        created_by = Staff.objects.get(id=created_by_id)
    except Staff.DoesNotExist:
        raise ExpenseServiceError(f"Staff {created_by_id} not found")

    expense_head = payload.get('expenseHead', '')
    custom_head = payload.get('customHead')

    if expense_head == 'other' and not custom_head:
        raise ExpenseServiceError("customHead is required when expenseHead is 'other'")

    expense_date = datetime.fromisoformat(payload['date'].rstrip('Z').split('+')[0]).date()
    amount = Decimal(str(payload['amount']))

    expense = ExpenseEntry.objects.create(
        outlet=outlet,
        date=expense_date,
        expense_head=expense_head,
        custom_head=custom_head,
        amount=amount,
        payment_mode=payload.get('paymentMode'),
        reference_no=payload.get('referenceNo'),
        notes=payload.get('notes'),
        created_by=created_by,
    )

    logger.info(f"Expense {expense.id} created: {expense_head} ₹{amount}")
    return expense


@transaction.atomic
def create_sales_return(payload: Dict[str, Any], outlet_id: str, created_by_id: str) -> SalesReturn:
    """
    Atomically create a sales return with stock reversal.

    Steps:
    1. Validate original sale exists and belongs to outlet
    2. Validate qty_returned <= original SaleItem.qty_strips for each item
    3. Generate return_no with SELECT FOR UPDATE
    4. Create SalesReturn + SalesReturnItems
    5. Reverse stock: batch.qty_strips += qty_returned
    6. Increment SaleItem.qty_returned for each returned line (C10)
    7. Reverse the double-entry journal atomically (C1)
    8. If refundMode='credit_note' → update customer.outstanding -= totalAmount
       + create LedgerEntry
    """
    try:
        outlet = Outlet.objects.get(id=outlet_id)
    except Outlet.DoesNotExist:
        raise ReturnServiceError(f"Outlet {outlet_id} not found")

    try:
        created_by = Staff.objects.get(id=created_by_id)
    except Staff.DoesNotExist:
        raise ReturnServiceError(f"Staff {created_by_id} not found")

    original_sale_id = payload.get('originalSaleId') or payload.get('original_sale_id')
    manual_override = False
    if original_sale_id:
        try:
            original_sale = SaleInvoice.objects.get(id=original_sale_id, outlet=outlet)
        except SaleInvoice.DoesNotExist:
            from apps.accounts.models import JournalEntry
            je = JournalEntry.objects.filter(id=original_sale_id, outlet=outlet).first()
            if je:
                original_sale = None
                manual_override = True
                override_reason = payload.get('overrideReason') or payload.get('override_reason') or payload.get('reason') or f"Return against Daybook Bill ({je.narration})"
            else:
                raise ReturnServiceError(f"Sale invoice {original_sale_id} not found for this outlet")

        if original_sale and original_sale.is_cancelled:
            # its whole value is already out of the books and the GST returns: a return would take it out again
            raise ReturnServiceError("A cancelled bill cannot be returned.")

        if original_sale and SalesReturn.objects.filter(original_sale=original_sale).exists():
            raise ReturnServiceError(
                "This invoice already has an active return. Please modify the existing return instead."
            )
    else:
        original_sale = None
        manual_override = True
        
        # Permission check
        if created_by.role not in ['admin', 'manager']:
            raise ReturnServiceError("Permission denied: Only managers or admins can create manual override returns.")
            
        override_reason = payload.get('overrideReason') or payload.get('override_reason') or payload.get('reason')
        if not override_reason:
            raise ReturnServiceError("Standalone returns require an explicit override reason.")

    items_payload = payload.get('items', [])
    if not items_payload:
        raise ReturnServiceError("Return must have at least one item")

    return_date_raw = payload.get('returnDate') or payload.get('return_date') or timezone.now().isoformat()
    if isinstance(return_date_raw, str):
        return_date = datetime.fromisoformat(return_date_raw.rstrip('Z').split('+')[0]).date()
    elif isinstance(return_date_raw, date):
        return_date = return_date_raw
    else:
        return_date = timezone.now().date()

    refund_mode = payload.get('refundMode') or payload.get('refund_mode') or 'cash'

    # Validate each item and collect data
    items_to_create = []
    total_amount = Decimal('0')

    for item_data in items_payload:
        sale_item_id = item_data.get('saleItemId') or item_data.get('sale_item_id')
        batch_id = item_data.get('batchId') or item_data.get('batch_id')
        pack_size_hint = item_data.get('packSize') or item_data.get('pack_size') or 1
        strips = int(item_data.get('qtyStrips') or item_data.get('qty_strips') or 0)
        loose = int(item_data.get('qtyLoose') or item_data.get('qty_loose') or 0)
        units_from_strips = (strips * pack_size_hint) + loose

        qty_returned = int(item_data.get('qtyReturned') or item_data.get('qty_returned') or item_data.get('qty') or units_from_strips)
        return_rate = Decimal(str(item_data.get('returnRate') or item_data.get('return_rate') or item_data.get('rate', 0)))

        sale_item = None
        if original_sale:
            try:
                sale_item = SaleItem.objects.get(id=sale_item_id, invoice=original_sale)
            except SaleItem.DoesNotExist:
                raise ReturnServiceError(f"SaleItem {sale_item_id} not found on invoice {original_sale_id}")

            # C8: guard against over-returning across multiple return transactions
            already_returned = sale_item.qty_returned  # tracked by C10's field
            
            # Determine pack_size from SaleItem first, then fall back to the batch.
            # SaleItem.pack_size can be NULL on old records created before this field
            # was populated — in that case, the batch's frozen pack_size is authoritative.
            batch_for_lookup = Batch.objects.filter(id=batch_id, outlet=outlet).first()
            pack_size = (
                sale_item.pack_size
                or (batch_for_lookup.pack_size if batch_for_lookup else None)
                or 1
            )

            # Calculate total units (tablets/capsules) originally sold
            original_total_units = (sale_item.qty_strips * pack_size) + sale_item.qty_loose
            
            if qty_returned + already_returned > original_total_units:
                raise ReturnServiceError(
                    f"Cannot return {qty_returned} unit(s) of '{sale_item.product_name}'. "
                    f"Original qty: {original_total_units}, already returned: {already_returned}."
                )

        batch = None
        if batch_id:
            batch = Batch.objects.filter(id=batch_id, outlet=outlet).first()
        if not batch:
            product_id = item_data.get('productId') or item_data.get('product_id')
            from apps.inventory.models import Product
            product = None
            if product_id:
                product = Product.objects.filter(id=product_id).first()
            if not product and item_data.get('productName'):
                product = Product.objects.filter(name__iexact=item_data.get('productName'), outlet_products__outlet=outlet).first()
                if not product:
                    product = Product.objects.filter(name__icontains=item_data.get('productName')).first()
            if product:
                batch = Batch.objects.filter(product=product, outlet=outlet).first()
                if not batch:
                    batch_no_val = item_data.get('batchNo') or f"RET-{datetime.now().strftime('%y%m%d')}"
                    batch = Batch.objects.create(
                        outlet=outlet,
                        product=product,
                        batch_no=batch_no_val,
                        expiry_date=datetime.now().date().replace(year=datetime.now().year + 2),
                        pack_size=pack_size_hint,
                        mrp=return_rate,
                        sale_rate=return_rate,
                        qty_strips=0,
                        qty_loose=0,
                    )
        if not batch:
            raise ReturnServiceError(f"Batch {batch_id or 'for item'} not found in inventory. Please select a valid product.")

        if original_sale:
            # Security: ensure the return batch_id matches the batch on the original SaleItem.
            if str(sale_item.batch_id) != str(batch_id):
                raise ReturnServiceError(
                    f"Batch mismatch for '{sale_item.product_name}': "
                    f"return batch {batch_id} does not match original sale batch {sale_item.batch_id}."
                )
            product_name = sale_item.product_name
            batch_no = sale_item.batch_no
        else:
            pack_size = batch.pack_size or 1
            product_name = batch.product.name
            batch_no = batch.batch_no

        item_total = return_rate * (Decimal(str(qty_returned)) / Decimal(str(pack_size)))
        item_total = item_total.quantize(Decimal('0.01'))
        if sale_item is not None:
            try:
                check_return_value(sale_item, pack_size, qty_returned, item_total)
            except ReturnValueError as e:
                raise ReturnServiceError(str(e))
        total_amount += item_total

        items_to_create.append({
            'sale_item': sale_item,
            'batch': batch,
            'pack_size': pack_size,  # carry resolved pack_size for stock reversal
            'product_name': product_name,
            'batch_no': batch_no,
            'qty_returned': qty_returned,
            'return_rate': return_rate,
            'total_amount': item_total,
        })

    deduction_amount = Decimal(str(payload.get('deductionAmount') or payload.get('deduction_amount') or payload.get('adjustmentAmount') or 0))
    if deduction_amount < 0:
        deduction_amount = Decimal('0')
    net_refund_amount = max(Decimal('0'), total_amount - deduction_amount)

    # Generate return number (SELECT FOR UPDATE inside atomic)
    return_no = generate_return_number(outlet)

    # Create SalesReturn
    reason = override_reason if manual_override else (payload.get('reason') or payload.get('overrideReason') or '')
    sales_return = SalesReturn.objects.create(
        outlet=outlet,
        original_sale=original_sale,
        return_no=return_no,
        return_date=return_date,
        reason=reason,
        total_amount=net_refund_amount,
        deduction_amount=deduction_amount,
        refund_mode=refund_mode,
        created_by=created_by,
        manual_override=manual_override
    )
    
    if manual_override:
        from apps.audit import recorder
        recorder.after_commit(recorder.record(
            'return.manual_override', actor=created_by, entity=sales_return, entity_label=sales_return.return_no, module='billing',
            action='create_manual_override_return', amount=total_amount, reason=reason, severity='warning',
            metadata={'role_used': created_by.role, 'total_amount': float(total_amount)},
        ))

    # C1: all mutations are inside the @transaction.atomic decorator —
    # any failure (including journal reversal) rolls back everything atomically.

    # Create items, reverse stock, and update per-item qty_returned (C10)
    return_items = []
    for item_data in items_to_create:
        return_items.append(SalesReturnItem(
            sales_return=sales_return,
            original_sale_item=item_data['sale_item'],
            batch=item_data['batch'],
            product_name=item_data['product_name'],
            batch_no=item_data['batch_no'],
            qty_returned=item_data['qty_returned'],
            return_rate=item_data['return_rate'],
            total_amount=item_data['total_amount'],
        ))
        # Reverse stock (The Strip Builder Logic!)
        batch = item_data['batch']
        
        # Use the resolved pack_size carried from the validation step above.
        # This is authoritative: it came from sale_item.pack_size first,
        # falling back to batch.pack_size if the sale_item field is NULL.
        pack_size = item_data['pack_size']
        
        # 2. Add the returned tablets directly to the loose tray first
        batch.qty_loose += item_data['qty_returned']
        
        # 3. MAGIC: If the loose tray has enough to make a full strip, consolidate it!
        while batch.qty_loose >= pack_size:
            batch.qty_strips += 1
            batch.qty_loose -= pack_size
            
        # Save BOTH fields to the database
        batch.save(update_fields=['qty_strips', 'qty_loose'])
        # C10: track how much of this line item has been returned
        sale_item = item_data['sale_item']
        if sale_item:
            sale_item.qty_returned += item_data['qty_returned']
            sale_item.save(update_fields=['qty_returned'])

    SalesReturnItem.objects.bulk_create(return_items)

    # Post stock ledger entries for each returned item (SALE_RETURN = stock comes back IN)
    from apps.inventory.services import post_stock_ledger_entry
    if original_sale and original_sale.customer:
        customer_name = original_sale.customer.name
    else:
        customer_name = 'Walk-in'
    for item_data in items_to_create:
        batch = item_data['batch']
        # Use the same resolved pack_size (consistent with validation + stock reversal above)
        pack_size = item_data['pack_size']
        returned_in_strips = Decimal(str(item_data['qty_returned'])) / Decimal(str(pack_size))

        post_stock_ledger_entry(
            outlet=outlet,
            product=batch.product,
            batch=batch,
            txn_type='SALE_RETURN',
            txn_date=return_date,
            voucher_type='Sale Return',
            voucher_number=return_no,
            party_name=customer_name,
            qty_in=returned_in_strips,
            qty_out=0,
            rate=item_data['return_rate'],
            source_object=sales_return,
        )

    # Handle credit note
    if refund_mode == 'credit_note' and original_sale and original_sale.customer:
        customer = original_sale.customer
        # what is credited is what is given back: the goods' value less any deduction
        customer.outstanding = max(Decimal('0'), customer.outstanding - net_refund_amount)
        customer.save(update_fields=['outstanding'])

        prev_balance = _last_ledger_balance(outlet, customer=customer)
        LedgerEntry.objects.create(
            outlet=outlet,
            entity_type='customer',
            customer=customer,
            date=return_date,
            entry_type='credit_note',
            reference_no=return_no,
            description=f"Sales return {return_no} - credit note",
            debit=Decimal('0'),
            credit=net_refund_amount,
            running_balance=prev_balance - net_refund_amount,
        )

    # C1: post the credit-note journal for what was returned. Inside the @transaction.atomic decorator, so any
    # exception here rolls back the SalesReturn, stock changes, and qty_returned updates.
    from apps.accounts.journal_service import post_sales_return
    post_sales_return(sales_return)
    logger.info(f"SalesReturn {return_no} created: ₹{total_amount}")
    return sales_return
