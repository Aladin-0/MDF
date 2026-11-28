"""
A GST snapshot is a copy of a document. When the document is saved again (edited, cancelled) or deleted, the copy is
dropped and the next report rebuilds it (`gst_snapshot_service.ensure_gst_snapshots`). This covers every way a
document can change, so no billing, return or purchase code has to remember the GST returns.
"""
from django.db.models.signals import post_delete, post_save

from apps.reports.models import GSTTransactionSnapshot

# A save that names its fields and touches none of these cannot change what goes into a return.
_GST_FIELDS = {
    'is_cancelled', 'is_return', 'status', 'invoice_no', 'invoice_date', 'return_date', 'date', 'customer', 'distributor',
    'grand_total', 'total_amount', 'deduction_amount', 'taxable_amount', 'gst_amount', 'cess_amount', 'subtotal',
    'cgst_amount', 'sgst_amount', 'igst_amount', 'invoice_discount', 'is_interstate', 'place_of_supply',
}

_KINDS = {
    'billing.SaleInvoice': 'sale',
    'billing.SalesReturn': 'sales_return',
    'purchases.PurchaseInvoice': 'purchase',
    'accounts.DebitNote': 'purchase_return',
}


def _drop(sender, instance):
    GSTTransactionSnapshot.objects.filter(
        outlet_id=instance.outlet_id, transaction_type=_KINDS[sender._meta.label], document_id=instance.pk).delete()


def _saved(sender, instance, created=False, update_fields=None, raw=False, **kwargs):
    if created or raw:
        return
    if update_fields and not _GST_FIELDS.intersection(update_fields):
        return
    _drop(sender, instance)


def _deleted(sender, instance, **kwargs):
    _drop(sender, instance)


def connect():
    from django.apps import apps
    for label in _KINDS:
        model = apps.get_model(label)
        post_save.connect(_saved, sender=model, dispatch_uid=f'gst-snapshot-save-{label}')
        post_delete.connect(_deleted, sender=model, dispatch_uid=f'gst-snapshot-delete-{label}')
