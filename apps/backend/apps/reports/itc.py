"""
Who gives input tax credit.

A supplier with no GSTIN gives none: their purchases and purchase returns stay out of GSTR-3B until a GSTIN is entered
on the supplier or on its ledger. Decided each time a return is built and never stored on a report row, so entering the
GSTIN brings the credit back without rebuilding anything. Reverse-charge and import purchases are not affected.
"""
from decimal import Decimal

from apps.core.gst_state import code_from_gstin

ZERO = Decimal('0.00')


def has_gstin(*gstins) -> bool:
    """One of these is a GSTIN (it starts with a state code; 'URD' or a blank is not one)."""
    return any(code_from_gstin(g) for g in gstins)


def supplier_has_gstin(distributor, outlet) -> bool:
    """On the supplier record, or on its ledger in this outlet."""
    return has_gstin(distributor.gstin, *(l.gstin for l in distributor.ledgers.filter(outlet=outlet)))


def unregistered_documents(model, ids, db='default') -> dict:
    """{document id: supplier name} for those of `ids` (PurchaseInvoice or DebitNote) whose supplier has no GSTIN."""
    from apps.accounts.models import Ledger

    rows = list(model.objects.using(db).filter(id__in=list(ids)).values_list(
        'id', 'outlet_id', 'distributor_id', 'distributor__name', 'distributor__gstin'))
    on_ledger = {
        (supplier, outlet)
        for supplier, outlet, gstin in Ledger.objects.using(db)
        .filter(linked_distributor_id__in={r[2] for r in rows}).values_list('linked_distributor_id', 'outlet_id', 'gstin')
        if has_gstin(gstin)
    }
    return {document: name for document, outlet, supplier, name, gstin in rows
            if not has_gstin(gstin) and (supplier, outlet) not in on_ledger}


def rows_without_credit(rows, db='default') -> dict:
    """{report row pk: supplier name} for the purchase / purchase return rows that give no credit."""
    from apps.accounts.models import DebitNote
    from apps.purchases.models import PurchaseInvoice

    documents = {'purchase': PurchaseInvoice, 'purchase_return': DebitNote}
    rows = [r for r in rows if not r.snapshot_json.get('is_rcm') and not r.snapshot_json.get('is_import')]
    left_out, judged = {}, set()
    for kind, model in documents.items():
        mine = [r for r in rows if r.transaction_type == kind]
        if not mine:
            continue
        ids = [r.document_id for r in mine]
        found = set(model.objects.using(db).filter(id__in=ids).values_list('id', flat=True))
        unregistered = unregistered_documents(model, found, db)
        for row in mine:
            if row.document_id in found:
                judged.add(row.pk)
                if row.document_id in unregistered:
                    left_out[row.pk] = unregistered[row.document_id]
    # a row whose document is gone is judged on what it recorded (a row that recorded nothing is counted as before)
    for row in rows:
        recorded = row.snapshot_json
        if row.pk not in judged and 'distributor_gstin' in recorded and not has_gstin(recorded['distributor_gstin']):
            left_out[row.pk] = recorded.get('distributor_name') or row.document_number
    return left_out


def left_out_notice(left_out) -> str:
    """What to tell the user about credit that is not claimed ('' when there is none)."""
    if not left_out or not left_out['documents']:
        return ''
    names = sorted(left_out['suppliers'])
    shown = ', '.join(names[:5]) + (f' and {len(names) - 5} more' if len(names) > 5 else '')
    return (f"Input tax credit of Rs {left_out['gst']:.2f} on {left_out['documents']} purchase document(s) is not claimed: "
            f"no GSTIN for {shown}. Enter the GSTIN on the supplier to claim it.")
