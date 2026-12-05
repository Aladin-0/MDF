import logging
from decimal import Decimal
from datetime import timedelta, datetime
from typing import Dict, List, Any
from django.db import transaction
from django.core.exceptions import ValidationError

from apps.core.models import Outlet
from apps.accounts.models import Staff
from apps.accounts.models import Ledger
from apps.accounts.journal_service import post_purchase_invoice
from apps.inventory.models import MasterProduct, Batch
from apps.purchases.landing import landing_rate_per_pack, landing_includes_gst, for_batch as landing_for_batch
from apps.purchases.models import PurchaseInvoice, PurchaseItem, Distributor
from apps.billing.models import LedgerEntry, PaymentEntry, PaymentAllocation

logger = logging.getLogger(__name__)


class PurchaseServiceError(Exception):
    """Custom exception raised when purchase save validation fails.

    `code` and `item_index` (0-based line of the purchase) let the screen put the cursor on the line that is wrong
    (PKG errors use INVALID_PKG / PACK_SIZE_CONFLICT)."""

    def __init__(self, message='', code='PURCHASE_ERROR', item_index=None):
        super().__init__(message)
        self.code = code
        self.item_index = item_index


def check_line_quantities(items_payload):
    """
    Something must come in on every line: paid packs, free packs, or both. A line the distributor gave entirely free
    (qty 0, free 3) is valid; negative figures, or a line with neither, are refused. The screen enforces the same rule
    (`hasQuantity` in lib/purchaseLine.ts).
    """
    for idx, line in enumerate(items_payload or []):
        try:
            paid = int(line.get('qty', 0) or 0)
            free = int(line.get('freeQty', 0) or 0)
        except (TypeError, ValueError):
            raise PurchaseServiceError(f"Item {idx + 1}: quantity must be a whole number.", code='INVALID_QTY', item_index=idx)
        if paid < 0 or free < 0:
            raise PurchaseServiceError("Quantities cannot be negative.", code='INVALID_QTY', item_index=idx)
        if paid + free <= 0:
            raise PurchaseServiceError(f"Item {idx + 1}: enter the quantity or the free quantity.", code='INVALID_QTY', item_index=idx)


def _line_label(idx, item_payload, master_product):
    name = (master_product.name if master_product else None) or item_payload.get('customProductName') or 'medicine'
    return f"Item {idx + 1} ({name})"


def _line_pkg(item_payload, master_product, idx):
    """
    This line's PKG as a whole number 1..MAX_PURCHASE_PKG. Not given at all -> the product's own pack size. Anything given that is not a
    sensible whole number is REFUSED (never turned into 1 or cut to an integer): a wrong pack size silently creates or loses stock.
    """
    from apps.inventory.pack_rules import parse_purchase_pkg, MAX_PURCHASE_PKG
    raw = item_payload.get('pkg')
    if raw is None:
        size = master_product.pack_size if master_product and master_product.pack_size else 1
        return max(int(size), 1)
    try:
        return parse_purchase_pkg(raw)
    except ValueError as e:
        raise PurchaseServiceError(
            f"{_line_label(idx, item_payload, master_product)}: PKG (units per pack) {e}. Enter how many units are in one pack, 1 to {MAX_PURCHASE_PKG}.",
            code='INVALID_PKG', item_index=idx,
        )


def _same_batch_same_pack(batch, new_pkg, idx, label):
    """A second line of the SAME batch in one invoice must use the same pack size: one batch has one pack."""
    if new_pkg != batch.pack_size:
        raise PurchaseServiceError(
            f"{label}: this batch appears twice on the invoice with different PKG ({batch.pack_size} and {new_pkg}). "
            f"One batch has one pack size: use the same PKG, or a different batch number.",
            code='PACK_SIZE_CONFLICT', item_index=idx,
        )


def _adopt_pack_size(batch, new_pkg, idx, label, own_strips=0):
    """
    Give an EXISTING batch the pack size of this line.

    The batch stores its stock as a number of packs, so changing the pack size of a batch that holds stock re-labels every pack on the
    shelf (100 strips of 10 = 1,000 units would become 100 strips of 15 = 1,500 units that do not exist). So it is only allowed when the
    batch holds nothing but what THIS purchase put in (`own_strips`): nothing from earlier purchases, nothing sold, no loose units.
    """
    if new_pkg == batch.pack_size:
        return
    if batch.qty_strips != own_strips or batch.qty_loose:
        raise PurchaseServiceError(
            f"{label}: batch {batch.batch_no} is already in stock as packs of {batch.pack_size}, but this line says PKG {new_pkg}. "
            f"A batch has one pack size, and changing it would change the stock already on the shelf. "
            f"Enter {batch.pack_size}, use a different batch number, or correct the batch's pack size in Inventory first.",
            code='PACK_SIZE_CONFLICT', item_index=idx,
        )
    batch.pack_size = new_pkg


class OverpaymentError(Exception):
    """Raised when payment allocation attempts to overpay an invoice or payment total doesn't match."""
    pass


@transaction.atomic
def atomic_purchase_save(payload: Dict[str, Any], outlet_id: str, created_by_id: str) -> PurchaseInvoice:
    """
    Atomically save a purchase invoice with items, batch creation/merging, and ledger entry.

    All operations are wrapped in a single transaction — if any step fails, the entire
    transaction rolls back.

    Args:
        payload: Dictionary matching CreatePurchasePayload interface from TypeScript
        outlet_id: Outlet UUID
        created_by_id: Staff UUID who created this purchase

    Returns:
        Created PurchaseInvoice instance

    Raises:
        PurchaseServiceError: If validation fails (outlet, distributor, etc.)
        ValidationError: If batch or ledger validation fails
        Other DB exceptions if transaction fails
    """

    try:
        # ─── Step 1: Validate and get Outlet ───────────────────────────────────────
        try:
            outlet = Outlet.objects.get(id=outlet_id)
        except Outlet.DoesNotExist:
            raise PurchaseServiceError(f"Outlet {outlet_id} not found")

        logger.info(f"Processing purchase for outlet {outlet.name}")

        # ─── Step 2: Validate and get Distributor (ledger-first or legacy) ────────────
        party_ledger_id = payload.get('partyLedgerId')

        if not party_ledger_id:
            raise PurchaseServiceError("partyLedgerId is required")

        if party_ledger_id:
            # Marg-style: party selected as a Ledger (Sundry Creditor)
            try:
                party_ledger = Ledger.objects.select_for_update().get(
                    id=party_ledger_id, outlet=outlet
                )
            except Ledger.DoesNotExist:
                raise PurchaseServiceError(f"Ledger {party_ledger_id} not found")

            if party_ledger.linked_distributor:
                distributor = party_ledger.linked_distributor
            else:
                # Auto-create a Distributor from ledger data and link it
                distributor = Distributor.objects.create(
                    outlet=outlet,
                    name=party_ledger.name,
                    phone=party_ledger.phone or '',
                    address=party_ledger.address or '',
                    city=party_ledger.station or '',
                    state=party_ledger.state or '',   # ← carry state for interstate GST routing
                    gstin=party_ledger.gstin or None,
                    drug_license_no=party_ledger.dl_no or None,
                    is_active=True,
                )
                party_ledger.linked_distributor = distributor
                party_ledger.save(update_fields=['linked_distributor'])

        logger.info(f"Distributor: {distributor.name}")

        invoice_no = payload.get('invoiceNo')
        if invoice_no:
            if PurchaseInvoice.objects.filter(
                outlet=outlet,
                distributor=distributor,
                invoice_no=invoice_no,
                status='POSTED'
            ).exists():
                raise PurchaseServiceError(f"Purchase invoice '{invoice_no}' from this distributor already exists.")

        # ─── Step 3: Get or create Staff (created_by) ──────────────────────────────────
        try:
            created_by = Staff.objects.get(id=created_by_id)
        except Staff.DoesNotExist:
            raise PurchaseServiceError(f"Staff {created_by_id} not found")

        # ─── Step 4: Create PurchaseInvoice ────────────────────────────────────────────
        # Parse invoice date - strip any timezone suffix (Z or +05:30); app runs in IST natively.
        invoice_date_str = str(payload.get('invoiceDate') or '').strip().rstrip('Z').split('+')[0]
        if not invoice_date_str:
            raise PurchaseServiceError("Invoice date is required (YYYY-MM-DD)")
        try:
            invoice_date = datetime.fromisoformat(invoice_date_str)
        except ValueError:
            raise PurchaseServiceError(f"Invalid invoice date format '{invoice_date_str}'. Expected YYYY-MM-DD.")
        current_year = datetime.now().year
        if 20 <= invoice_date.year < 100:
            invoice_date = invoice_date.replace(year=2000 + invoice_date.year)
        elif invoice_date.year < 2000 or invoice_date.year > current_year + 1:
            invoice_date = invoice_date.replace(year=current_year)

        purchase_type = payload.get('purchaseType', 'credit')  # Default to credit

        # Compute due_date if not provided and purchase_type is credit
        due_date = None
        raw_due = str(payload.get('dueDate') or '').strip().rstrip('Z').split('+')[0]
        if raw_due:
            try:
                due_date = datetime.fromisoformat(raw_due).date()
            except ValueError:
                raise PurchaseServiceError(f"Invalid due date format '{raw_due}'. Expected YYYY-MM-DD.")
        elif purchase_type == 'credit':
            due_date = invoice_date.date() + timedelta(days=distributor.credit_days)

        grand_total = Decimal(str(payload['grandTotal']))

        purchase_invoice = PurchaseInvoice.objects.create(
            outlet=outlet,
            distributor=distributor,
            invoice_no=payload['invoiceNo'],
            invoice_date=invoice_date.date(),
            due_date=due_date,
            purchase_type=purchase_type,
            purchase_order_ref=payload.get('purchaseOrderRef'),
            godown=payload.get('godown', 'main'),
            subtotal=Decimal(str(payload['subtotal'])),
            discount_amount=Decimal(str(payload.get('discountAmount') or 0)),
            invoice_discount=max(
                Decimal(str(payload.get('invoiceDiscount') or 0)),
                Decimal(str(payload['subtotal'])) - Decimal(str(payload['taxableAmount'])) - Decimal(str(payload.get('discountAmount') or 0))
            ),
            taxable_amount=Decimal(str(payload['taxableAmount'])),
            gst_amount=Decimal(str(payload['gstAmount'])),
            cess_amount=Decimal(str(payload.get('cessAmount') or 0)),
            freight=Decimal(str(payload.get('freight', 0))),
            round_off=Decimal(str(payload.get('roundOff', 0))),
            ledger_adjustment=Decimal(str(payload.get('ledgerAdjustment', 0))),
            ledger_note=payload.get('ledgerNote') or None,
            grand_total=grand_total,
            amount_paid=grand_total if purchase_type == 'cash' else Decimal('0'),
            outstanding=Decimal('0') if purchase_type == 'cash' else grand_total,
            notes=payload.get('notes'),
            created_by=created_by,
        )

        logger.info(f"Created PurchaseInvoice {purchase_invoice.invoice_no} with ID {purchase_invoice.id}")

        # ─── Step 5: Process items and batch creation/merging ───────────────────────────
        # Cache for tracking batches created/merged in this transaction
        batch_cache: Dict[tuple, Batch] = {}
        purchase_items = []

        items_payload = payload.get('items', [])
        if not items_payload:
            raise PurchaseServiceError("Purchase must have at least one item")
        check_line_quantities(items_payload)

        for idx, item_payload in enumerate(items_payload):
            # Get or fallback MasterProduct
            master_product = None
            prod_id = item_payload.get('masterProductId') or item_payload.get('productId')
            if prod_id:
                try:
                    master_product = MasterProduct.objects.get(id=prod_id)
                    # --- OCR learning: remember "name as printed on bill" -> product ---
                    # update_or_create so a user's correction replaces an earlier
                    # wrong pick instead of being ignored forever.
                    ocr_name = item_payload.get('ocrOriginalName')
                    if ocr_name:
                        from apps.purchases.ocr_matching import alias_key
                        ocr_key = alias_key(ocr_name)
                        # Always (re)write — even when the bill name equals the
                        # product name — so a correction replaces any earlier
                        # wrong alias stored under the same key.
                        if ocr_key:
                            from apps.inventory.models import MasterProductAlias
                            MasterProductAlias.objects.update_or_create(
                                outlet=outlet,
                                alias_name=ocr_key,
                                defaults={'product': master_product}
                            )
                except MasterProduct.DoesNotExist:
                    logger.warning(f"MasterProduct {prod_id} not found, creating custom product")

            # Batch lookup key: (batch_no, expiry_date)
            batch_no = item_payload['batchNo']
            raw_expiry = item_payload['expiryDate']
            try:
                expiry_date = datetime.fromisoformat(raw_expiry.rstrip('Z').split('+')[0]).date()
            except (ValueError, TypeError):
                import re as _re
                m = _re.match(r'^(\d{1,2})[\/\-](\d{2,4})$', raw_expiry)
                if m:
                    month = int(m.group(1))
                    year_raw = m.group(2)
                    year = int(year_raw) + 2000 if len(year_raw) == 2 else int(year_raw)
                    if not (1 <= month <= 12):
                        raise PurchaseServiceError(
                            f"Item {idx + 1}: invalid expiry month {month} in '{raw_expiry}'"
                        )
                    from datetime import date as _date
                    expiry_date = _date(year, month, 1)
                else:
                    raise PurchaseServiceError(
                        f"Item {idx + 1}: unrecognised expiry date format '{raw_expiry}'. "
                        f"Use YYYY-MM-DD or MM/YY."
                    )
            # A batch is identified by (product, batch no, expiry). The product was missing from this key, so two
            # DIFFERENT products sharing a batch number on one invoice were merged into one batch: the second
            # product's stock was added to the first product's batch.
            batch_key = (str(master_product.id) if master_product else None, batch_no, expiry_date)

            # ─── QUANTITY UNIT CONTRACT ─────────────────────────────────────────────
            # item_payload['qty']       = strips/packs purchased (e.g. 10)
            # item_payload['freeQty']   = free strips/packs (e.g. 2)
            # item_payload['actualQty'] = total loose units = (qty+freeQty) * pack_size
            #                             Saved to PurchaseItem.actual_qty for audit ONLY.
            #                             NEVER use actualQty for Batch.qty_strips.
            #
            # Batch.qty_strips must always be in STRIPS, never in loose units.
            # total_stock property handles the strips → units conversion on read.
            # ────────────────────────────────────────────────────────────────────────
            
            if int(item_payload.get('qtyLoose', 0)) > 0:
                raise ValidationError("Inbound stock must be full units (packs/strips), loose quantities are not supported.")

            # Calculate total strips purchased including free goods
            total_strips = int(item_payload['qty']) + int(item_payload.get('freeQty', 0))
            label = _line_label(idx, item_payload, master_product)
            new_pkg = _line_pkg(item_payload, master_product, idx)

            # Check if batch already exists in this transaction (batch_cache)
            if batch_key in batch_cache:
                batch = batch_cache[batch_key]
                batch.qty_strips += total_strips
                batch.mrp = Decimal(str(item_payload['mrp']))
                batch.ptr = Decimal(str(item_payload.get('ptr', 0)))
                batch.pts = Decimal(str(item_payload.get('pts', 0)))
                batch.purchase_rate = Decimal(str(item_payload.get('baseLandingRate', item_payload['purchaseRate'])))
                _same_batch_same_pack(batch, new_pkg, idx, label)
                batch.save(update_fields=['qty_strips', 'mrp', 'ptr', 'pts', 'purchase_rate'])
                logger.info(f"Merged batch {batch_no}, updated rates/qty, total={batch.qty_strips}")
            else:
                # Check if batch exists in inventory for this outlet
                try:
                    batch = Batch.objects.get(
                        outlet=outlet,
                        batch_no=batch_no,
                        expiry_date=expiry_date,
                        product=master_product
                    )
                    _adopt_pack_size(batch, new_pkg, idx, label)          # BEFORE the packs are added: it counts what is already on the shelf
                    batch.qty_strips += total_strips
                    batch.mrp = Decimal(str(item_payload['mrp']))
                    batch.ptr = Decimal(str(item_payload.get('ptr', 0)))
                    batch.pts = Decimal(str(item_payload.get('pts', 0)))
                    batch.purchase_rate = Decimal(str(item_payload.get('baseLandingRate', item_payload['purchaseRate'])))
                    batch.save(update_fields=['qty_strips', 'mrp', 'ptr', 'pts', 'purchase_rate', 'pack_size'])
                    logger.info(f"Merged batch {batch_no}, updated rates/qty, total={batch.qty_strips}")
                except Batch.DoesNotExist:
                    # Create new batch
                    batch = Batch.objects.create(
                        outlet=outlet,
                        product=master_product,
                        batch_no=batch_no,
                        expiry_date=expiry_date,
                        mrp=Decimal(str(item_payload['mrp'])),
                        ptr=Decimal(str(item_payload.get('ptr', 0))),
                        pts=Decimal(str(item_payload.get('pts', 0))),
                        purchase_rate=Decimal(str(item_payload.get('baseLandingRate', item_payload['purchaseRate']))),
                        pack_size=new_pkg,
                        pack_unit=master_product.pack_unit if master_product else 'tablet',
                        pack_type=(master_product.pack_type if (master_product and master_product.pack_type) else 'strip'),
                        qty_strips=total_strips,
                        qty_loose=0,
                        rack_location='',
                    )
                    logger.info(f"Created new batch {batch_no} with qty_strips={total_strips} strips")

                # Cache the batch for potential merging in this transaction
                batch_cache[batch_key] = batch

            qty_val = int(item_payload['qty'])
            actual_qty_val = (qty_val + int(item_payload.get('freeQty', 0))) * batch.pack_size      # (qty + free) x PKG: never the browser's figure
            gst_amount_val = Decimal(str(item_payload['gstAmount']))
            purchase_rate_val = Decimal(str(item_payload['purchaseRate']))
            
            if qty_val > 0:
                gst_per_unit = (gst_amount_val / Decimal(qty_val)).quantize(Decimal('0.0001'))
            elif actual_qty_val > 0:
                gst_per_unit = (gst_amount_val / Decimal(actual_qty_val)).quantize(Decimal('0.0001'))
            else:
                gst_per_unit = Decimal('0.0000')
                
            freight_per_unit = Decimal(str(item_payload.get('freightPerUnit', 0)))
            other_cost_per_unit = Decimal(str(item_payload.get('otherCostPerUnit', 0)))

            # Landing cost of one pack: cost after discounts over paid + free packs, plus GST when the outlet counts
            # it as a cost, plus freight. One rule (purchases/landing.py).
            landing_rate = landing_rate_per_pack(
                purchase_rate_val, qty_val, item_payload.get('freeQty', 0), item_payload.get('discountPct', 0),
                item_payload.get('cashDiscountPct', 0), item_payload.get('gstRate', 0), item_payload.get('cess', 0),
                freight_per_unit, other_cost_per_unit, include_gst=landing_includes_gst(outlet),
            )
            # ... and it goes on the BATCH, which is what billing sells from. It used to stay on the purchase line only,
            # so the batch had no landing cost and billing held the sale to the supplier's PTR instead.
            batch.landing_rate = landing_for_batch(landing_rate)
            batch.save(update_fields=['landing_rate'])

            # Create PurchaseItem (denormalized snapshot)
            purchase_item = PurchaseItem(
                invoice=purchase_invoice,
                batch=batch,
                master_product=master_product,
                custom_product_name=item_payload.get('customProductName'),
                is_custom_product=item_payload.get('isCustomProduct', False),
                hsn_code=item_payload.get('hsnCode'),
                batch_no=batch_no,
                expiry_date=expiry_date,
                pkg=batch.pack_size,
                qty=qty_val,
                actual_qty=actual_qty_val,
                free_qty=int(item_payload.get('freeQty', 0)),
                purchase_rate=purchase_rate_val,
                discount_pct=Decimal(str(item_payload.get('discountPct', 0))),
                cash_discount_pct=Decimal(str(item_payload.get('cashDiscountPct', 0))),
                gst_rate=Decimal(str(item_payload.get('gstRate', 0))),
                cess=Decimal(str(item_payload.get('cess', 0))),
                mrp=Decimal(str(item_payload['mrp'])),
                ptr=Decimal(str(item_payload['ptr'])),
                pts=Decimal(str(item_payload['pts'])),
                taxable_amount=Decimal(str(item_payload['taxableAmount'])),
                gst_amount=gst_amount_val,
                cess_amount=Decimal(str(item_payload.get('cessAmount', 0))),
                total_amount=Decimal(str(item_payload['totalAmount'])),
                freight_per_unit=freight_per_unit,
                other_cost_per_unit=other_cost_per_unit,
                gst_per_unit=gst_per_unit,
                landing_rate=landing_rate,
            )
            purchase_items.append(purchase_item)

        # Bulk create all PurchaseItems
        PurchaseItem.objects.bulk_create(purchase_items)
        logger.info(f"Created {len(purchase_items)} PurchaseItems")

        from apps.inventory.services import post_stock_ledger_entry
        for pi in purchase_items:
            post_stock_ledger_entry(
                outlet         = purchase_invoice.outlet,
                product        = pi.master_product,
                batch          = pi.batch,
                txn_type       = 'PURCHASE_IN',
                txn_date       = purchase_invoice.invoice_date,
                voucher_type   = 'Purchase Invoice',
                voucher_number = purchase_invoice.invoice_no,
                party_name     = purchase_invoice.distributor.name,
                qty_in         = pi.qty + pi.free_qty,
                qty_out        = 0,
                rate           = pi.purchase_rate,
                source_object  = pi,
            )

        # ─── Step 6: Create LedgerEntry (append-only) ──────────────────────────────────
        # Query the last ledger entry for this distributor to calculate running balance
        last_ledger = LedgerEntry.objects.filter(
            outlet=outlet,
            distributor=distributor,
        ).order_by('-date', '-created_at').first()

        if last_ledger:
            running_balance = last_ledger.running_balance + grand_total
        else:
            # First entry for this distributor
            running_balance = grand_total

        ledger_entry = LedgerEntry.objects.create(
            outlet=outlet,
            entity_type='distributor',
            distributor=distributor,
            date=invoice_date.date(),
            entry_type='purchase',
            reference_no=purchase_invoice.invoice_no,
            description=f"Purchase from {distributor.name}",
            debit=grand_total,
            credit=Decimal('0'),
            running_balance=running_balance,
        )
        logger.info(f"Created LedgerEntry with running_balance={running_balance}")

        # ─── Step 7a: Invoice Posting ──────────────────────────────────────────────────
        # Post the purchase invoice to the general ledger. Always credits the
        # Distributor Ledger (Sundry Creditors) to establish vendor billing volume.
        try:
            post_purchase_invoice(purchase_invoice, distributor_ledger=party_ledger)
        except Exception as e:
            logger.error(f"Journal posting failed for purchase {purchase_invoice.id}: {e}")
            raise  # Re-raise to rollback entire transaction

        # ─── Step 7b: Payment Posting (cash purchases only) ────────────────────────────
        # Immediately settle the liability created in Step 7a.
        # Dr. Distributor Ledger   grand_total
        # Cr. Cash                 grand_total
        if purchase_type == 'cash':
            try:
                from apps.accounts.journal_service import _get_ledger, _create_lines_and_update_balances
                from apps.accounts.models import JournalEntry

                cash_ledger = _get_ledger(outlet, 'Cash')
                payment_je = JournalEntry.objects.create(
                    outlet=outlet,
                    source_type='PURCHASE_PAYMENT',
                    source_id=purchase_invoice.id,
                    date=invoice_date.date(),
                    narration=f"Cash payment for Purchase Invoice {purchase_invoice.invoice_no}",
                )
                _create_lines_and_update_balances(payment_je, [
                    ('debit',  party_ledger, grand_total),
                    ('credit', cash_ledger,  grand_total),
                ])
                logger.info(
                    f"Posted cash payment journal {payment_je.id} for purchase "
                    f"{purchase_invoice.invoice_no} grand_total={grand_total}"
                )
            except Exception as e:
                logger.error(f"Cash payment journal failed for purchase {purchase_invoice.id}: {e}")
                raise

        # Receiving against a purchase order: link it and update the PO (received quantities, Partial / Completed) in THIS transaction,
        # so a failed invoice leaves the PO untouched.
        if payload.get('purchaseOrderId'):
            from apps.purchases.po_services import link_invoice_to_po
            link_invoice_to_po(purchase_invoice, payload['purchaseOrderId'], created_by)

        logger.info(f"Purchase {purchase_invoice.invoice_no} completed successfully")

        pass

        from apps.audit.core import flags, orchestrator
        from apps.audit.core.registry import SnapshotBuilderRegistry
        if flags.is_v2_write_enabled():
            new_snapshot_v2 = SnapshotBuilderRegistry.build_snapshot(purchase_invoice)
            orchestrator.record_mutation(
                entity=purchase_invoice,
                action="CREATE",
                module="purchases",
                old_snapshot={},
                new_snapshot=new_snapshot_v2,
                reason_code="CREATED",
                reason_text="Purchase Invoice created",
                metadata={"payload": payload}
            )

        return purchase_invoice  # return created invoice

    except PurchaseServiceError:
        # Re-raise our custom exceptions as-is
        raise
    except ValidationError as e:
        # Database/model validation errors
        logger.error(f"Validation error during purchase save: {e}")
        raise PurchaseServiceError(f"Validation error: {str(e)}")
    except Exception as e:
        # Unexpected errors
        logger.error(f"Unexpected error during purchase save: {e}", exc_info=True)
        raise PurchaseServiceError(f"Unexpected error: {str(e)}")


@transaction.atomic
def bill_by_bill_payment_allocate(payload: Dict[str, Any], outlet_id: str, created_by_id: str) -> PaymentEntry:
    """
    Atomically allocate a payment to specific purchase invoices (bill-by-bill, Marg-style).

    Validates that payment total matches sum of allocations, updates invoice outstanding/amount_paid,
    creates denormalized PaymentAllocation records, and creates a ledger credit entry.
    All operations are wrapped in transaction.atomic() — any failure rolls back entire transaction.

    Args:
        payload: Dict with keys:
            - distributorId: Distributor UUID
            - date: Payment date (ISO format string)
            - totalAmount: Total payment amount (Decimal or number)
            - paymentMode: Payment mode (cash/upi/card/cheque/bank_transfer)
            - allocations: List of {purchaseInvoiceId, allocatedAmount}
            - referenceNo: Optional (UTR/check/txn ID)
            - notes: Optional
        outlet_id: Outlet UUID
        created_by_id: Staff UUID who recorded payment

    Returns:
        Created PaymentEntry instance

    Raises:
        OverpaymentError: If allocations don't sum to totalAmount or invoice would be overpaid
        ValidationError: If validation fails
        Outlet.DoesNotExist: If outlet not found
        Distributor.DoesNotExist: If distributor not found
    """

    try:
        # ─── Step 1: Validate Outlet and Distributor ────────────────────────────────────
        try:
            outlet = Outlet.objects.get(id=outlet_id)
        except Outlet.DoesNotExist:
            raise

        distributor_id = payload.get('distributorId')
        try:
            distributor = Distributor.objects.get(id=distributor_id, outlet=outlet)
        except Distributor.DoesNotExist:
            raise

        try:
            created_by = Staff.objects.get(id=created_by_id)
        except Staff.DoesNotExist:
            raise

        logger.info(
            f"Processing payment to {distributor.name} at outlet {outlet.name}: "
            f"₹{payload['totalAmount']}"
        )

        # ─── Step 2: Parse Payment Details ────────────────────────────────────────────────
        payment_date = datetime.fromisoformat(payload['date'].rstrip('Z').split('+')[0]).date()
        total_amount = Decimal(str(payload['totalAmount']))
        allocations = payload.get('allocations', [])

        if not allocations:
            raise OverpaymentError("Payment must have at least one allocation")

        # ─── Step 3: Validate Allocation Sum ──────────────────────────────────────────────
        allocation_sum = Decimal('0')
        invoices_to_update = {}  # Key: invoice_id, Value: (invoice, allocated_amount)

        for alloc in allocations:
            invoice_id = alloc.get('purchaseInvoiceId')
            allocated_amount = Decimal(str(alloc.get('allocatedAmount')))
            allocation_sum += allocated_amount

            # Fetch invoice and validate
            try:
                invoice = PurchaseInvoice.objects.get(id=invoice_id, outlet=outlet)
            except PurchaseInvoice.DoesNotExist:
                raise OverpaymentError(f"Invoice {invoice_id} not found for outlet")

            # Check for overpayment on this invoice
            if allocated_amount > invoice.outstanding:
                raise OverpaymentError(
                    f"Overpayment for invoice {invoice.invoice_no}: "
                    f"trying to allocate ₹{allocated_amount}, outstanding is ₹{invoice.outstanding}"
                )

            invoices_to_update[invoice_id] = (invoice, allocated_amount)

        # Validate total allocation matches payment amount
        if abs(float(allocation_sum) - float(total_amount)) > 0.01:
            raise OverpaymentError(
                f"Allocation sum (₹{allocation_sum}) must equal payment amount (₹{total_amount})"
            )

        logger.info(f"Validation passed: ₹{allocation_sum} allocated across {len(invoices_to_update)} invoices")

        # ─── Step 4: Create PaymentEntry ──────────────────────────────────────────────────
        payment_entry = PaymentEntry.objects.create(
            outlet=outlet,
            distributor=distributor,
            date=payment_date,
            total_amount=total_amount,
            payment_mode=payload.get('paymentMode'),
            reference_no=payload.get('referenceNo'),
            notes=payload.get('notes'),
            created_by=created_by,
        )

        logger.info(f"Created PaymentEntry {payment_entry.id}")

        # ─── Step 5: Update Invoices and Create PaymentAllocation Records ─────────────────
        payment_allocations = []

        for invoice_id, (invoice, allocated_amount) in invoices_to_update.items():
            # Snapshot invoice state BEFORE payment
            allocation_record = PaymentAllocation(
                payment=payment_entry,
                invoice=invoice,
                invoice_no=invoice.invoice_no,
                invoice_date=invoice.invoice_date,
                invoice_total=invoice.grand_total,
                current_outstanding=invoice.outstanding,
                allocated_amount=allocated_amount,
            )
            payment_allocations.append(allocation_record)

            # Update invoice outstanding and amount_paid
            invoice.outstanding = invoice.outstanding - allocated_amount
            invoice.amount_paid = invoice.amount_paid + allocated_amount
            invoice.save(update_fields=['outstanding', 'amount_paid'])

            logger.debug(
                f"Updated {invoice.invoice_no}: outstanding={invoice.outstanding}, "
                f"amount_paid={invoice.amount_paid}"
            )

        # Bulk create PaymentAllocation records
        PaymentAllocation.objects.bulk_create(payment_allocations)
        logger.info(f"Created {len(payment_allocations)} PaymentAllocation records")

        # ─── Step 6: Create LedgerEntry (Credit Entry) ────────────────────────────────────
        # Query the last ledger entry for this distributor to calculate running balance
        last_ledger = LedgerEntry.objects.filter(
            outlet=outlet,
            distributor=distributor,
        ).order_by('-date', '-created_at').first()

        if last_ledger:
            running_balance = last_ledger.running_balance - total_amount  # Credit reduces balance
        else:
            # First entry
            running_balance = -total_amount

        ledger_entry = LedgerEntry.objects.create(
            outlet=outlet,
            entity_type='distributor',
            distributor=distributor,
            date=payment_date,
            entry_type='payment',
            reference_no=str(payment_entry.id)[:20],
            description=f"Payment from distributor {distributor.name}",
            debit=Decimal('0'),
            credit=total_amount,
            running_balance=running_balance,
        )

        logger.info(f"Created LedgerEntry with running_balance={running_balance}")
        logger.info(f"Payment allocation completed successfully")

        pass

        return payment_entry

    except OverpaymentError as e:
        # Re-raise as-is
        logger.error(f"Overpayment error: {str(e)}", exc_info=True)
        raise
    except (Outlet.DoesNotExist, Distributor.DoesNotExist, Staff.DoesNotExist) as e:
        logger.error(f"Entity not found: {e}")
        raise
    except ValidationError as e:
        logger.error(f"Validation error during payment allocation: {e}")
        raise OverpaymentError(f"Validation error: {str(e)}")
    except Exception as e:
        logger.error(f"Unexpected error during payment allocation: {e}", exc_info=True)
        raise OverpaymentError(f"Unexpected error: {str(e)}")


def rebuild_distributor_ledger(outlet_id: str, distributor_id: str, from_date):
    """Recalculate running_balance for a distributor from a specific date."""
    entries = LedgerEntry.objects.filter(
        outlet_id=outlet_id, 
        distributor_id=distributor_id, 
        date__gte=from_date
    ).order_by('date', 'created_at')
    
    prev = LedgerEntry.objects.filter(
        outlet_id=outlet_id, 
        distributor_id=distributor_id, 
        date__lt=from_date
    ).order_by('-date', '-created_at').first()
    
    running = prev.running_balance if prev else Decimal('0')
    
    for entry in entries:
        running = running + entry.debit - entry.credit
        LedgerEntry.objects.filter(pk=entry.pk).update(running_balance=running)


def parse_purchase_expiry(raw):
    """
    The expiry date of a purchase line. Accepts ISO dates and the 'MM/YY' / 'MM/YYYY' forms the form allows.
    One parser, used by the over-consumption guard AND the re-apply step: the guard used to key on the raw
    text ('12/27') while the re-apply keyed on the parsed date, so they never matched and a valid edit of a
    partly-sold batch was refused.
    """
    import re as _re
    from datetime import date as _date
    try:
        return datetime.fromisoformat(str(raw).rstrip('Z').split('+')[0]).date()
    except (ValueError, TypeError):
        m = _re.match(r'^(\d{1,2})[\/\-](\d{2,4})$', str(raw or ''))
        if m:
            month = int(m.group(1))
            year_raw = m.group(2)
            year = int(year_raw) + 2000 if len(year_raw) == 2 else int(year_raw)
            if 1 <= month <= 12:
                return _date(year, month, 1)
        raise PurchaseServiceError("Invalid expiry format")


@transaction.atomic
def atomic_purchase_update(purchase_id: str, payload: Dict[str, Any], outlet_id: str, updated_by_id: str) -> PurchaseInvoice:
    """
    Atomically update an existing purchase invoice with items, batch modifications, and ledger entries.
    """
    try:
        from apps.accounts.models import JournalEntry
        from apps.accounts.services import LedgerService
        from apps.accounts.journal_service import _get_ledger, _create_lines_and_update_balances

        # ─── Step 1: Validate and get PurchaseInvoice ─────────────────────────────
        try:
            purchase_invoice = PurchaseInvoice.objects.select_for_update().get(id=purchase_id, outlet_id=outlet_id)
        except PurchaseInvoice.DoesNotExist:
            raise PurchaseServiceError(f"Purchase {purchase_id} not found")

        # What the bill looked like BEFORE this edit. Step 5 overwrites these fields on the same object, so
        # anything that needs the old date / distributor / type must read it here (the stock-ledger rebuild used
        # min(new, new) and so never went back to the old date).
        old_invoice_date = purchase_invoice.invoice_date
        old_distributor_id = purchase_invoice.distributor_id
        old_purchase_type = purchase_invoice.purchase_type

        from apps.accounts.models import Staff
        staff = Staff.objects.filter(id=updated_by_id).first()
        if purchase_invoice.outstanding <= 0:
            if not staff or (staff.role not in ('admin', 'super_admin') and not staff.can_modify_paid_purchases):
                raise PurchaseServiceError("Cannot modify a fully paid purchase invoice. Missing 'can_modify_paid_purchases' permission.")

        # --- Reason Code and Old Snapshot ---
        reason_code = payload.get('revisionReasonCode')
        reason_text = payload.get('revisionReasonText')
        if not reason_code or not reason_text:
            raise PurchaseServiceError("Editing a purchase invoice requires a reason code and explanation.")
        if len(reason_text.strip()) < 10:
            raise PurchaseServiceError("Reason explanation must be at least 10 characters.")

        # --- The same integrity rules as creating a purchase ---
        items_in_payload = payload.get('items') or []
        if not items_in_payload:
            # An empty list used to delete every line, zero all the batches and keep the grand total.
            raise PurchaseServiceError("Purchase must have at least one item.")
        check_line_quantities(items_in_payload)

        from apps.audit.core.registry import SnapshotBuilderRegistry
        old_snapshot = SnapshotBuilderRegistry.build_snapshot(purchase_invoice)

        old_invoice_no = purchase_invoice.invoice_no
        outlet = Outlet.objects.get(id=outlet_id)

        # --- Payments already made against this bill (bill-by-bill allocations) ---
        # The edit sets the new total/outstanding from the payload and never looked at the allocations, so a
        # bill with 800 paid could be edited down to 600 (outstanding -200, allocations of 800 against a 600
        # bill), or switched between cash and credit while payments existed (cash refunded in the books,
        # still shown as paid / or paid twice).
        from django.db.models import Sum
        from apps.billing.models import PaymentAllocation
        allocated_paid = PaymentAllocation.objects.filter(invoice=purchase_invoice).aggregate(
            total=Sum('allocated_amount'))['total'] or Decimal('0')
        new_purchase_type = payload.get('purchaseType', 'credit')
        if allocated_paid > 0:
            if new_purchase_type != old_purchase_type:
                raise PurchaseServiceError(
                    "Cannot change the purchase type of a bill that already has payments recorded against it.")
            if new_purchase_type == 'credit' and Decimal(str(payload['grandTotal'])) < allocated_paid:
                raise PurchaseServiceError(
                    f"The bill total cannot be lower than the payments already made against it (₹{allocated_paid}).")

        # ─── Step 2: Validate and get Distributor ─────────────────────────────────
        party_ledger_id = payload.get('partyLedgerId')
        if not party_ledger_id:
            raise PurchaseServiceError("partyLedgerId is required")

        try:
            party_ledger = Ledger.objects.select_related('linked_distributor').get(
                id=party_ledger_id, outlet=outlet
            )
        except Ledger.DoesNotExist:
            raise PurchaseServiceError(f"Ledger {party_ledger_id} not found")

        if party_ledger.linked_distributor:
            distributor = party_ledger.linked_distributor
        else:
            raise PurchaseServiceError(f"Ledger {party_ledger_id} is not linked to a distributor")

        try:
            updated_by = Staff.objects.get(id=updated_by_id)
        except Staff.DoesNotExist:
            raise PurchaseServiceError(f"Staff {updated_by_id} not found")

        # ─── Step 3: Revert old items and batches ─────────────────────────────────
        # Use queryset .update() + Greatest(0) to bypass Batch.clean() validator.
        # If stock was partially sold since the purchase, a naive subtraction would
        # make qty_strips negative and raise ValidationError.
        from django.db.models import F
        from django.db.models.functions import Greatest
        from apps.inventory.models import Batch as BatchModel, StockLedger

        from django.contrib.contenttypes.models import ContentType
        from apps.purchases.models import PurchaseItem

        old_items = list(purchase_invoice.items.select_related('batch').all())
        batches_to_rebuild = set()

        # --- Over-Consumption Validation ---
        # Map old items to their quantities
        # Batches are identified by (product, batch no, expiry). The key used to omit the product, so two
        # products sharing a batch number on one invoice collapsed into one entry (and the dict assignment
        # kept only the LAST of several lines for the same batch, so 'purchased' was understated).
        # Lock the batches first so the stock figure being compared cannot change under us.
        _old_batch_ids = [i.batch_id for i in old_items if i.batch_id]
        if _old_batch_ids:
            list(BatchModel.objects.select_for_update().filter(id__in=_old_batch_ids).order_by('id'))

        old_batch_qtys = {}
        for old_item in old_items:
            if old_item.batch:
                b = BatchModel.objects.get(pk=old_item.batch_id)      # fresh (locked) stock figure
                bkey = (b.product_id, b.batch_no, b.expiry_date)
                entry = old_batch_qtys.setdefault(bkey, {'purchased': 0, 'current_stock': b.qty_strips})
                entry['purchased'] += old_item.qty + old_item.free_qty

        # Calculate new quantities from payload
        new_batch_qtys = {}
        new_by_no_expiry = {}
        for p_item in payload.get('items', []):
            expiry = parse_purchase_expiry(p_item.get('expiryDate'))
            bkey = (p_item.get('masterProductId'), p_item.get('batchNo'), expiry)
            # master product ids arrive as strings; batches carry UUID/int ids: compare as text
            bkey = (str(bkey[0]) if bkey[0] is not None else None, bkey[1], bkey[2])
            new_qty = int(p_item.get('qty', 0)) + int(p_item.get('freeQty', 0))
            new_batch_qtys[bkey] = new_batch_qtys.get(bkey, 0) + new_qty
            ne = (p_item.get('batchNo'), expiry)
            new_by_no_expiry[ne] = new_by_no_expiry.get(ne, 0) + new_qty

        # Validate that new_qty is not less than consumed_qty
        for (pid, bno, bexp), qtys in old_batch_qtys.items():
            consumed = qtys['purchased'] - qtys['current_stock']
            if consumed > 0:
                new_qty = new_batch_qtys.get((str(pid) if pid is not None else None, bno, bexp))
                if new_qty is None:
                    # the payload may not carry the product id (custom / unresolved product): fall back to
                    # batch no + expiry, but only when that pair is unambiguous on the old invoice
                    same = [k for k in old_batch_qtys if (k[1], k[2]) == (bno, bexp)]
                    new_qty = new_by_no_expiry.get((bno, bexp), 0) if len(same) == 1 else 0
                if new_qty < consumed:
                    raise PurchaseServiceError(f"stock error: Cannot reduce stock below already consumed quantity (consumed: {consumed}).")

        
        # Stock adjustments (expiry / damage write-offs) can be booked against specific purchase lines. Every edit
        # recreates the lines, which the database refuses for those (PROTECT) with a cryptic error; say why.
        if old_items:
            from apps.inventory.models import StockAdjustmentAllocation
            if StockAdjustmentAllocation.objects.filter(source_purchase_item__in=old_items).exists():
                raise PurchaseServiceError(
                    "This purchase has stock adjustments booked against it and cannot be edited. "
                    "Reverse those adjustments first.")

        # Revert old stock ledger entries by exact source object
        if old_items:
            pi_ctype = ContentType.objects.get_for_model(PurchaseItem)
            StockLedger.objects.filter(
                outlet=outlet,
                content_type=pi_ctype,
                object_id__in=[item.pk for item in old_items],
                txn_type='PURCHASE_IN'
            ).delete()
        old_batch_pk_map: Dict[tuple, int] = {}
        old_strips_by_batch: Dict[Any, int] = {}      # packs each batch got from THIS invoice before the edit
        old_pk_by_no_expiry: Dict[tuple, set] = {}
        for old_item in old_items:
            batch = old_item.batch
            if batch:
                total_strips = old_item.qty + old_item.free_qty
                old_strips_by_batch[batch.pk] = old_strips_by_batch.get(batch.pk, 0) + total_strips
                bkey = (str(batch.product_id) if batch.product_id is not None else None, batch.batch_no, batch.expiry_date)
                old_batch_pk_map[bkey] = batch.pk
                old_pk_by_no_expiry.setdefault((batch.batch_no, batch.expiry_date), set()).add(batch.pk)
                logger.info(f"[EDIT] Reverting batch {batch.batch_no}: removing {total_strips} strips, will update mrp/saleRate on re-apply")
                batches_to_rebuild.add(batch.pk)
            old_item.delete()

        # ─── Step 4: Revert old accounting ────────────────────────────────────────
        old_jes = JournalEntry.objects.filter(outlet=outlet, source_type='PURCHASE', source_id=purchase_invoice.id)
        for old_je in old_jes:
            for line in old_je.lines.all():
                LedgerService.update_balance(line.ledger.id, debit=line.credit_amount, credit=line.debit_amount)
            old_je.delete()
            
        if purchase_invoice.purchase_type == 'cash':
            old_cash_jes = JournalEntry.objects.filter(outlet=outlet, source_type='PURCHASE_PAYMENT', source_id=purchase_invoice.id)
            for old_je in old_cash_jes:
                for line in old_je.lines.all():
                    LedgerService.update_balance(line.ledger.id, debit=line.credit_amount, credit=line.debit_amount)
                old_je.delete()

        # ─── Step 5: Update PurchaseInvoice ───────────────────────────────────────
        invoice_date_str = str(payload.get('invoiceDate') or '').strip().rstrip('Z').split('+')[0]
        if not invoice_date_str:
            raise PurchaseServiceError("Invoice date is required (YYYY-MM-DD)")
        try:
            invoice_date = datetime.fromisoformat(invoice_date_str)
        except ValueError:
            raise PurchaseServiceError(f"Invalid invoice date format '{invoice_date_str}'. Expected YYYY-MM-DD.")
        current_year = datetime.now().year
        if 20 <= invoice_date.year < 100:
            invoice_date = invoice_date.replace(year=2000 + invoice_date.year)
        elif invoice_date.year < 2000 or invoice_date.year > current_year + 1:
            invoice_date = invoice_date.replace(year=current_year)
        purchase_type = payload.get('purchaseType', 'credit')

        due_date = None
        raw_due = str(payload.get('dueDate') or '').strip().rstrip('Z').split('+')[0]
        if raw_due:
            try:
                due_date = datetime.fromisoformat(raw_due).date()
            except ValueError:
                raise PurchaseServiceError(f"Invalid due date format '{raw_due}'. Expected YYYY-MM-DD.")
        elif purchase_type == 'credit':
            due_date = invoice_date.date() + timedelta(days=distributor.credit_days)

        grand_total = Decimal(str(payload['grandTotal']))

        purchase_invoice.distributor = distributor
        purchase_invoice.invoice_no = payload['invoiceNo']
        purchase_invoice.invoice_date = invoice_date.date()
        purchase_invoice.due_date = due_date
        purchase_invoice.purchase_type = purchase_type
        purchase_invoice.purchase_order_ref = payload.get('purchaseOrderRef')
        purchase_invoice.godown = payload.get('godown', 'main')
        purchase_invoice.subtotal = Decimal(str(payload['subtotal']))
        purchase_invoice.discount_amount = Decimal(str(payload.get('discountAmount') or 0))
        purchase_invoice.invoice_discount = max(
            Decimal(str(payload.get('invoiceDiscount') or 0)),
            Decimal(str(payload['subtotal'])) - Decimal(str(payload['taxableAmount'])) - Decimal(str(payload.get('discountAmount') or 0))
        )
        purchase_invoice.taxable_amount = Decimal(str(payload['taxableAmount']))
        purchase_invoice.gst_amount = Decimal(str(payload['gstAmount']))
        purchase_invoice.cess_amount = Decimal(str(payload.get('cessAmount') or 0))
        purchase_invoice.freight = Decimal(str(payload.get('freight', 0)))
        purchase_invoice.round_off = Decimal(str(payload.get('roundOff', 0)))
        purchase_invoice.ledger_adjustment = Decimal(str(payload.get('ledgerAdjustment', 0)))
        purchase_invoice.ledger_note = payload.get('ledgerNote') or None
        purchase_invoice.grand_total = grand_total
        
        if purchase_type == 'cash':
            purchase_invoice.amount_paid = grand_total
            purchase_invoice.outstanding = Decimal('0')
        else:
            if old_purchase_type == 'cash':
                # the old cash-payment journal was reversed above, so nothing has been paid yet; it used to keep
                # the old total as 'paid' and show a credit bill as settled
                purchase_invoice.amount_paid = Decimal('0')
            purchase_invoice.outstanding = grand_total - purchase_invoice.amount_paid
            
        purchase_invoice.notes = payload.get('notes')
        # created_by is who ENTERED the bill; the editor is recorded in the revision. (It was overwritten.)
        if purchase_invoice.created_by_id is None:
            purchase_invoice.created_by = updated_by
        purchase_invoice.save()

        # ─── Step 6: Create new items and batches ─────────────────────────────────
        batch_cache: Dict[tuple, Batch] = {}
        purchase_items = []
        items_payload = payload.get('items', [])

        for idx, item_payload in enumerate(items_payload):
            master_product = None
            if item_payload.get('masterProductId'):
                try:
                    master_product = MasterProduct.objects.get(id=item_payload['masterProductId'])
                except MasterProduct.DoesNotExist:
                    pass

            batch_no = item_payload['batchNo']
            expiry_date = parse_purchase_expiry(item_payload['expiryDate'])

            # product-aware key: two products may share a batch number on one invoice
            batch_key = (str(master_product.id) if master_product else None, batch_no, expiry_date)
            total_strips = int(item_payload['qty']) + int(item_payload.get('freeQty', 0))
            label = _line_label(idx, item_payload, master_product)
            new_pkg = _line_pkg(item_payload, master_product, idx)

            if batch_key in batch_cache:
                batch = batch_cache[batch_key]
                batch.qty_strips += total_strips
                batch.mrp = Decimal(str(item_payload['mrp']))
                batch.ptr = Decimal(str(item_payload.get('ptr', 0)))
                batch.pts = Decimal(str(item_payload.get('pts', 0)))
                batch.purchase_rate = Decimal(str(item_payload.get('baseLandingRate', item_payload['purchaseRate'])))
                # (a second line for the same batch used to overwrite the MRP just set above with the SALE rate)
                _same_batch_same_pack(batch, new_pkg, idx, label)
                batch.save(update_fields=['qty_strips', 'mrp', 'ptr', 'pts', 'purchase_rate'])
            else:
                # Prefer to look up batch by its original PK (saved from old_items) to avoid
                # master_product=None mismatch when product lookup fails.
                old_batch_pk = old_batch_pk_map.get(batch_key)
                if old_batch_pk is None:
                    # the product id may be missing/unresolved in the payload: fall back to batch no + expiry, but
                    # ONLY when exactly one old batch has that pair (otherwise we could grab another product's batch)
                    candidates = old_pk_by_no_expiry.get((batch_no, expiry_date), set())
                    if len(candidates) == 1:
                        old_batch_pk = next(iter(candidates))
                batch = None

                if old_batch_pk:
                    try:
                        batch = Batch.objects.get(pk=old_batch_pk, outlet=outlet)
                        logger.info(f"[EDIT] Found batch by PK {old_batch_pk} ({batch_no}): old_mrp={batch.mrp}, new_mrp={item_payload['mrp']}")
                    except Batch.DoesNotExist:
                        logger.warning(f"[EDIT] Batch pk={old_batch_pk} not found, falling back to search")
                        batch = None

                if batch is None:
                    try:
                        batch = Batch.objects.get(
                            outlet=outlet,
                            batch_no=batch_no,
                            expiry_date=expiry_date,
                            product=master_product
                        )
                        logger.info(f"[EDIT] Found batch by search ({batch_no}): old_mrp={batch.mrp}, new_mrp={item_payload['mrp']}")
                    except Batch.DoesNotExist:
                        batch = None

                if batch is not None:
                    batch.mrp = Decimal(str(item_payload['mrp']))
                    batch.ptr = Decimal(str(item_payload.get('ptr', 0)))
                    batch.pts = Decimal(str(item_payload.get('pts', 0)))
                    batch.purchase_rate = Decimal(str(item_payload.get('baseLandingRate', item_payload['purchaseRate'])))
                    # only the packs THIS invoice put in may be re-sized: anything else on the shelf (earlier purchases, sales, loose) would be re-labelled
                    _adopt_pack_size(batch, new_pkg, idx, label, own_strips=old_strips_by_batch.get(batch.pk, 0))
                    update_fields = ['mrp', 'ptr', 'pts', 'purchase_rate', 'pack_size']
                    if master_product and batch.product_id != master_product.id:
                        batch.product = master_product
                        if master_product.pack_unit:
                            batch.pack_unit = master_product.pack_unit
                        if master_product.pack_type:
                            batch.pack_type = master_product.pack_type
                        update_fields.extend(['product', 'pack_unit', 'pack_type'])
                    batch.save(update_fields=update_fields)
                    logger.info(f"[EDIT] Batch {batch_no} updated: mrp={batch.mrp}, product={batch.product_id}")
                else:
                    # Create a new batch — this item is for a truly new batch
                    batch = Batch.objects.create(
                        outlet=outlet,
                        product=master_product,
                        batch_no=batch_no,
                        expiry_date=expiry_date,
                        mrp=Decimal(str(item_payload['mrp'])),
                        ptr=Decimal(str(item_payload.get('ptr', 0))),
                        pts=Decimal(str(item_payload.get('pts', 0))),
                        purchase_rate=Decimal(str(item_payload.get('baseLandingRate', item_payload['purchaseRate']))),
                        pack_size=new_pkg,
                        pack_unit=master_product.pack_unit if master_product else 'tablet',
                        pack_type=(master_product.pack_type if (master_product and master_product.pack_type) else 'strip'),
                        qty_strips=total_strips,
                        qty_loose=0,
                        rack_location='',
                    )
                    logger.info(f"[EDIT] Created new batch {batch_no} with mrp={batch.mrp}")

                batch_cache[batch_key] = batch

            qty_val = int(item_payload['qty'])
            actual_qty_val = (qty_val + int(item_payload.get('freeQty', 0))) * batch.pack_size      # (qty + free) x PKG: never the browser's figure
            gst_amount_val = Decimal(str(item_payload['gstAmount']))
            purchase_rate_val = Decimal(str(item_payload['purchaseRate']))
            
            if qty_val > 0:
                gst_per_unit = (gst_amount_val / Decimal(qty_val)).quantize(Decimal('0.0001'))
            elif actual_qty_val > 0:
                gst_per_unit = (gst_amount_val / Decimal(actual_qty_val)).quantize(Decimal('0.0001'))
            else:
                gst_per_unit = Decimal('0.0000')
                
            freight_per_unit = Decimal(str(item_payload.get('freightPerUnit', 0)))
            other_cost_per_unit = Decimal(str(item_payload.get('otherCostPerUnit', 0)))

            # Landing cost of one pack: cost after discounts over paid + free packs, plus GST when the outlet counts
            # it as a cost, plus freight. One rule (purchases/landing.py).
            landing_rate = landing_rate_per_pack(
                purchase_rate_val, qty_val, item_payload.get('freeQty', 0), item_payload.get('discountPct', 0),
                item_payload.get('cashDiscountPct', 0), item_payload.get('gstRate', 0), item_payload.get('cess', 0),
                freight_per_unit, other_cost_per_unit, include_gst=landing_includes_gst(outlet),
            )
            # ... and it goes on the BATCH, which is what billing sells from. It used to stay on the purchase line only,
            # so the batch had no landing cost and billing held the sale to the supplier's PTR instead.
            batch.landing_rate = landing_for_batch(landing_rate)
            batch.save(update_fields=['landing_rate'])

            purchase_item = PurchaseItem(
                invoice=purchase_invoice,
                batch=batch,
                master_product=master_product,
                custom_product_name=item_payload.get('customProductName'),
                is_custom_product=item_payload.get('isCustomProduct', False),
                hsn_code=item_payload.get('hsnCode'),
                batch_no=batch_no,
                expiry_date=expiry_date,
                pkg=batch.pack_size,
                qty=qty_val,
                actual_qty=actual_qty_val,
                free_qty=int(item_payload.get('freeQty', 0)),
                purchase_rate=purchase_rate_val,
                discount_pct=Decimal(str(item_payload.get('discountPct', 0))),
                cash_discount_pct=Decimal(str(item_payload.get('cashDiscountPct', 0))),
                gst_rate=Decimal(str(item_payload.get('gstRate', 0))),
                cess=Decimal(str(item_payload.get('cess', 0))),
                mrp=Decimal(str(item_payload['mrp'])),
                ptr=Decimal(str(item_payload['ptr'])),
                pts=Decimal(str(item_payload['pts'])),
                taxable_amount=Decimal(str(item_payload['taxableAmount'])),
                gst_amount=gst_amount_val,
                cess_amount=Decimal(str(item_payload.get('cessAmount', 0))),
                total_amount=Decimal(str(item_payload['totalAmount'])),
                freight_per_unit=freight_per_unit,
                other_cost_per_unit=other_cost_per_unit,
                gst_per_unit=gst_per_unit,
                landing_rate=landing_rate,
            )
            purchase_items.append(purchase_item)

        PurchaseItem.objects.bulk_create(purchase_items)

        from apps.inventory.services import post_stock_ledger_entry, rebuild_stock_ledger
        for pi in purchase_items:
            post_stock_ledger_entry(
                outlet         = purchase_invoice.outlet,
                product        = pi.master_product or pi.batch.product,
                batch          = pi.batch,
                txn_type       = 'PURCHASE_IN',
                txn_date       = purchase_invoice.invoice_date,
                voucher_type   = 'Purchase Invoice',
                voucher_number = purchase_invoice.invoice_no,
                party_name     = purchase_invoice.distributor.name,
                qty_in         = pi.qty + pi.free_qty,
                qty_out        = 0,
                rate           = pi.purchase_rate,
                source_object  = pi,
            )
            batches_to_rebuild.add(pi.batch.pk)
            
        for batch_id in batches_to_rebuild:
            # from the earlier of the OLD and NEW date (the old one was lost: both operands were the new date)
            rebuild_stock_ledger(batch_id, min(old_invoice_date, purchase_invoice.invoice_date))

        # ─── Step 7: Update LedgerEntry ───────────────────────────────────────────
        # Invoice numbers are only unique PER distributor, so the row must be found by distributor as well
        # (matching on the number alone could take another distributor's "INV-1" and rewrite its payable).
        ledger_entry = LedgerEntry.objects.filter(
            outlet=outlet,
            entity_type='distributor',
            entry_type='purchase',
            reference_no=old_invoice_no,
            distributor_id=old_distributor_id,
        ).first()

        if ledger_entry:
            LedgerEntry.objects.filter(pk=ledger_entry.pk).update(
                debit=grand_total,
                date=invoice_date.date(),
                reference_no=payload['invoiceNo'],
                distributor=distributor
            )
            rebuild_distributor_ledger(outlet_id, distributor.id, min(ledger_entry.date, invoice_date.date()))
            if old_distributor_id != distributor.id:
                # the bill left the old distributor: its later running balances still included it
                rebuild_distributor_ledger(outlet_id, old_distributor_id, min(ledger_entry.date, invoice_date.date()))
        else:
            # Recreate LedgerEntry if not found
            last_ledger = LedgerEntry.objects.filter(
                outlet=outlet,
                distributor=distributor,
                date__lte=invoice_date.date()
            ).order_by('-date', '-created_at').first()
            running_balance = (last_ledger.running_balance if last_ledger else Decimal('0')) + grand_total
            LedgerEntry.objects.create(
                outlet=outlet,
                entity_type='distributor',
                distributor=distributor,
                date=invoice_date.date(),
                entry_type='purchase',
                reference_no=purchase_invoice.invoice_no,
                description=f"Purchase from {distributor.name}",
                debit=grand_total,
                credit=Decimal('0'),
                running_balance=running_balance,
            )
            rebuild_distributor_ledger(outlet_id, distributor.id, invoice_date.date())

        # ─── Step 8: Post new Journal ─────────────────────────────────────────────
        post_purchase_invoice(purchase_invoice, distributor_ledger=party_ledger)
        if purchase_type == 'cash':
            cash_ledger = _get_ledger(outlet, 'Cash')
            payment_je = JournalEntry.objects.create(
                outlet=outlet,
                source_type='PURCHASE_PAYMENT',
                source_id=purchase_invoice.id,
                date=invoice_date.date(),
                narration=f"Cash payment for Purchase Invoice {purchase_invoice.invoice_no}",
            )
            _create_lines_and_update_balances(payment_je, [
                ('debit',  party_ledger, grand_total),
                ('credit', cash_ledger,  grand_total),
            ])
        # --- Create Revision Record ---
        from apps.audit.core import orchestrator
        new_snapshot = SnapshotBuilderRegistry.build_snapshot(purchase_invoice)
        orchestrator.record_mutation(
            entity=purchase_invoice,
            action="UPDATE",
            module="purchases",
            old_snapshot=old_snapshot,
            new_snapshot=new_snapshot,
            reason_code=reason_code or 'OTHER',
            reason_text=reason_text or 'No reason provided',
            metadata={'payload': payload}
        )

        # Keep a linked purchase order in step with the edit (received quantities are derived from the posted invoices).
        from apps.purchases import po_services
        new_po = payload.get('purchaseOrderId')
        if new_po and str(new_po) != str(purchase_invoice.purchase_order_id or ''):
            previous = purchase_invoice.purchase_order
            po_services.link_invoice_to_po(purchase_invoice, new_po, updated_by)
            if previous:
                po_services.recompute_receipts(previous, updated_by)
        elif purchase_invoice.purchase_order_id:
            po_services.recompute_receipts(purchase_invoice.purchase_order, updated_by, purchase_invoice)

        return purchase_invoice  # return updated invoice

    except PurchaseServiceError:
        raise
    except ValidationError as e:
        raise PurchaseServiceError(f"Validation error: {str(e)}")
    except Exception as e:
        raise PurchaseServiceError(f"Unexpected error: {str(e)}")


class Rule37TrackerService:
    """
    Evaluates Purchase Invoices for 180-day ITC reversal and subsequent re-availments
    under CGST Rule 37. Idempotent design.
    """
    
    @classmethod
    def evaluate_invoices(cls, run_date=None):
        if not run_date:
            run_date = datetime.now().date()
            
        from apps.purchases.models import PurchaseInvoice, Rule37Adjustment
        
        # 1. Evaluate Reversals (Unpaid > 180 days)
        # We look at any invoice that still has an outstanding balance.
        invoices_with_balance = PurchaseInvoice.objects.filter(outstanding__gt=0).prefetch_related('rule37_adjustments')
        
        for inv in invoices_with_balance:
            rule37_due_date = inv.invoice_date + timedelta(days=180)
            
            # Check if reversal already proposed or approved
            existing_reversals = [adj for adj in inv.rule37_adjustments.all() if adj.action_type == 'REVERSAL_DUE']
            
            if not existing_reversals and run_date > rule37_due_date:
                # Need to trigger a reversal
                unpaid_amount = inv.outstanding
                amount_paid = inv.grand_total - unpaid_amount
                
                # Payment Allocation Traceability Check
                status = 'PROPOSED'
                if amount_paid > 0:
                    from apps.billing.models import PaymentAllocation
                    has_allocations = PaymentAllocation.objects.filter(invoice=inv).exists()
                    if not has_allocations:
                        status = 'NEEDS_REVIEW'
                
                # Snapshot ratio
                unpaid_ratio = (unpaid_amount / inv.grand_total).quantize(Decimal('0.0001')) if inv.grand_total > 0 else Decimal('0')
                
                rev_igst = (inv.gst_amount * unpaid_ratio).quantize(Decimal('0.01')) if inv.items.first() and inv.items.first().gst_amount > 0 and inv.outlet.state != inv.distributor.state else Decimal('0')
                rev_cgst = (inv.gst_amount / 2 * unpaid_ratio).quantize(Decimal('0.01')) if inv.items.first() and inv.items.first().gst_amount > 0 and inv.outlet.state == inv.distributor.state else Decimal('0')
                rev_sgst = (inv.gst_amount / 2 * unpaid_ratio).quantize(Decimal('0.01')) if inv.items.first() and inv.items.first().gst_amount > 0 and inv.outlet.state == inv.distributor.state else Decimal('0')
                rev_cess = (inv.cess_amount * unpaid_ratio).quantize(Decimal('0.01'))
                
                # If inter-state isn't easily determined by state, check the items or ledger, but for simplicity:
                # We can deduce from the actual item ITC.
                total_igst, total_cgst, total_sgst = Decimal('0'), Decimal('0'), Decimal('0')
                for item in inv.items.all():
                    if inv.outlet.state != inv.distributor.state:
                        total_igst += item.gst_amount
                    else:
                        total_cgst += item.gst_amount / 2
                        total_sgst += item.gst_amount / 2
                
                rev_igst = (total_igst * unpaid_ratio).quantize(Decimal('0.01'))
                rev_cgst = (total_cgst * unpaid_ratio).quantize(Decimal('0.01'))
                rev_sgst = (total_sgst * unpaid_ratio).quantize(Decimal('0.01'))
                
                Rule37Adjustment.objects.create(
                    invoice=inv,
                    status=status,
                    action_type='REVERSAL_DUE',
                    rule37_due_date=rule37_due_date,
                    days_outstanding_at_evaluation=(run_date - inv.invoice_date).days,
                    invoice_total_at_evaluation=inv.grand_total,
                    amount_paid_at_evaluation=amount_paid,
                    unpaid_amount_at_evaluation=unpaid_amount,
                    unpaid_ratio=unpaid_ratio,
                    reversed_igst=rev_igst,
                    reversed_cgst=rev_cgst,
                    reversed_sgst=rev_sgst,
                    reversed_cess=rev_cess,
                    metadata={"run_date": str(run_date)}
                )
                
        # 2. Evaluate Re-availments (Paid after reversal)
        invoices_with_reversals = PurchaseInvoice.objects.filter(rule37_adjustments__action_type='REVERSAL_DUE').distinct().prefetch_related('rule37_adjustments')
        
        for inv in invoices_with_reversals:
            reversals = [adj for adj in inv.rule37_adjustments.all() if adj.action_type == 'REVERSAL_DUE' and adj.status in ('APPROVED', 'INCLUDED_IN_EXPORT')]
            if not reversals:
                continue
                
            reversal = reversals[0] # Take the primary reversal
            
            # Check current paid amount
            current_paid_amount = inv.grand_total - inv.outstanding
            
            # The paid amount *at the time of reversal*
            paid_at_reversal = reversal.amount_paid_at_evaluation
            
            # If we paid more since the reversal
            if current_paid_amount > paid_at_reversal:
                # Cumulative newly paid amount
                newly_paid_total = current_paid_amount - paid_at_reversal
                newly_paid_ratio = (newly_paid_total / inv.grand_total).quantize(Decimal('0.0001')) if inv.grand_total > 0 else Decimal('0')
                
                # Traceability check
                status = 'PROPOSED'
                from apps.billing.models import PaymentAllocation
                if current_paid_amount > 0 and not PaymentAllocation.objects.filter(invoice=inv).exists():
                    status = 'NEEDS_REVIEW'
                
                # Calculate what the total re-availment *should* be for this newly paid ratio
                total_igst, total_cgst, total_sgst = Decimal('0'), Decimal('0'), Decimal('0')
                for item in inv.items.all():
                    if inv.outlet.state != inv.distributor.state:
                        total_igst += item.gst_amount
                    else:
                        total_cgst += item.gst_amount / 2
                        total_sgst += item.gst_amount / 2
                        
                target_reavail_igst = (total_igst * newly_paid_ratio).quantize(Decimal('0.01'))
                target_reavail_cgst = (total_cgst * newly_paid_ratio).quantize(Decimal('0.01'))
                target_reavail_sgst = (total_sgst * newly_paid_ratio).quantize(Decimal('0.01'))
                target_reavail_cess = (inv.cess_amount * newly_paid_ratio).quantize(Decimal('0.01'))
                
                # Subtract already proposed/approved re-availments
                existing_reavailments = [adj for adj in inv.rule37_adjustments.all() if adj.action_type == 'REAVAILMENT_ELIGIBLE']
                
                already_reavailed_igst = sum(adj.reversed_igst for adj in existing_reavailments)
                already_reavailed_cgst = sum(adj.reversed_cgst for adj in existing_reavailments)
                already_reavailed_sgst = sum(adj.reversed_sgst for adj in existing_reavailments)
                already_reavailed_cess = sum(adj.reversed_cess for adj in existing_reavailments)
                
                net_reavail_igst = target_reavail_igst - already_reavailed_igst
                net_reavail_cgst = target_reavail_cgst - already_reavailed_cgst
                net_reavail_sgst = target_reavail_sgst - already_reavailed_sgst
                net_reavail_cess = target_reavail_cess - already_reavailed_cess
                
                # Ensure we only create a new record if there is a net positive amount to re-avail
                if any(v > Decimal('0') for v in [net_reavail_igst, net_reavail_cgst, net_reavail_sgst, net_reavail_cess]):
                    Rule37Adjustment.objects.create(
                        invoice=inv,
                        status=status,
                        action_type='REAVAILMENT_ELIGIBLE',
                        source_reversal=reversal,
                        rule37_due_date=inv.invoice_date + timedelta(days=180),
                        days_outstanding_at_evaluation=(run_date - inv.invoice_date).days,
                        invoice_total_at_evaluation=inv.grand_total,
                        amount_paid_at_evaluation=current_paid_amount,
                        unpaid_amount_at_evaluation=inv.outstanding,
                        unpaid_ratio=(inv.outstanding / inv.grand_total).quantize(Decimal('0.0001')),
                        reversed_igst=net_reavail_igst,
                        reversed_cgst=net_reavail_cgst,
                        reversed_sgst=net_reavail_sgst,
                        reversed_cess=net_reavail_cess,
                        target_gstr3b_table='4(A)(5)', # Default for re-availment reclaim
                        metadata={"run_date": str(run_date), "cumulative_reclaim": True}
                    )
