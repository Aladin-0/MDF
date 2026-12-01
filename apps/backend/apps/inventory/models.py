from django.db import models
from django.utils import timezone
from apps.inventory.pack_rules import PACK_TYPE_LABELS
from django.core.exceptions import ValidationError
import uuid
from django.conf import settings
from django.contrib.postgres.indexes import GinIndex, OpClass
from django.db.models.functions import Upper


class OutletFilteredManager(models.Manager):
    """Custom manager that filters queries by outletId for outlet-specific models."""

    def for_outlet(self, outlet_id):
        """Filter queryset by outlet_id."""
        return self.filter(outlet_id=outlet_id)


class MasterProduct(models.Model):
    """Global product catalog (not outlet-specific)."""

    DRUG_TYPE_CHOICES = [
        ('allopathy', 'Allopathy'),
        ('ayurveda', 'Ayurveda'),
        ('homeo', 'Homeopathy'),
        ('surgical', 'Surgical / Device'),
        ('general', 'General / FMCG'),
        ('fmcg', 'FMCG'),
    ]

    SCHEDULE_TYPE_CHOICES = [
        ('OTC',        'OTC / General'),
        ('G',          'Schedule G'),
        ('H',          'Schedule H'),
        ('H1',         'Schedule H1'),
        ('X',          'Schedule X'),
        ('C',          'Schedule C (Biological)'),
        ('Narcotic',   'Narcotic (NDPS)'),
        ('Ayurvedic',  'Ayurvedic / Herbal'),
        ('Surgical',   'Surgical / Device'),
        ('Cosmetic',   'Cosmetic'),
        ('Veterinary', 'Veterinary'),
    ]

    PACK_TYPE_CHOICES = list(PACK_TYPE_LABELS)  # one list: see pack_rules.py

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=255)
    composition = models.TextField()
    manufacturer = models.CharField(max_length=255)
    category = models.CharField(max_length=100)
    drug_type = models.CharField(max_length=20, choices=DRUG_TYPE_CHOICES)
    schedule_type = models.CharField(max_length=20, choices=SCHEDULE_TYPE_CHOICES, default='OTC')
    hsn_code = models.CharField(max_length=20, blank=True, null=True, db_index=True)
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    pack_size = models.IntegerField(help_text='Number of units per pack (e.g., 10 tablets per strip)')
    pack_unit = models.CharField(max_length=50, help_text='Unit name (e.g., tablet, capsule, ml, etc.)')
    pack_type = models.CharField(max_length=20, choices=PACK_TYPE_CHOICES)
    barcode = models.CharField(max_length=100, null=True, blank=True, unique=True)
    is_fridge = models.BooleanField(default=False, help_text='Requires cold storage')
    is_discontinued = models.BooleanField(default=False)
    image_url = models.URLField(null=True, blank=True)
    mrp = models.DecimalField(max_digits=10, decimal_places=2, default=0, help_text='Default catalog MRP')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'inventory_masterproduct'
        ordering = ['name']
        indexes = [
            models.Index(fields=['hsn_code']),
            models.Index(fields=['schedule_type']),
            models.Index(fields=['drug_type']),
            GinIndex(fields=['name'], name='master_prod_name_trgm_gin', opclasses=['gin_trgm_ops']),
            GinIndex(fields=['composition'], name='master_prod_comp_trgm_gin', opclasses=['gin_trgm_ops']),
            GinIndex(fields=['manufacturer'], name='master_prod_mfg_trgm_gin', opclasses=['gin_trgm_ops']),
            # Django turns `icontains` / `istartswith` into UPPER(col::text) LIKE UPPER(...), which the plain-column
            # indexes above cannot serve: the medicine search was scanning the whole catalogue on every keystroke.
            # These indexes are on exactly that expression (migration 0031).
            GinIndex(OpClass(Upper('name'), name='gin_trgm_ops'), name='master_prod_uname_trgm_gin'),
            GinIndex(OpClass(Upper('composition'), name='gin_trgm_ops'), name='master_prod_ucomp_trgm_gin'),
            GinIndex(OpClass(Upper('manufacturer'), name='gin_trgm_ops'), name='master_prod_umfg_trgm_gin'),
        ]

    def __str__(self):
        return f"{self.name} ({self.pack_size}{self.pack_unit})"


class OutletProductConfig(models.Model):
    """Outlet-specific inventory configuration and thresholds for a product."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    outlet = models.ForeignKey('core.Outlet', on_delete=models.CASCADE, related_name='product_configs')
    product = models.ForeignKey(MasterProduct, on_delete=models.CASCADE, related_name='outlet_configs')
    
    min_qty = models.DecimalField(max_digits=10, decimal_places=2, default=0, help_text='Low-stock threshold in strips')
    reorder_qty = models.DecimalField(max_digits=10, decimal_places=2, default=0, help_text='Suggested reorder quantity')
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'inventory_outletproductconfig'
        unique_together = [['outlet', 'product']]
        indexes = [
            models.Index(fields=['outlet', 'product']),
        ]

    def __str__(self):
        return f"{self.outlet.name} config for {self.product.name}"

    # The minimum decides "low stock" on the inventory list, the medicine search and the home dashboard, all of which
    # are cached under the outlet's inventory version. Changing it moves no stock, so nothing else bumped that version
    # and the screens kept the old low-stock flags for up to 2 minutes. Bumped now, and again once the change commits
    # (so a page cached in between by another request cannot keep the old answer).
    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        _refresh_outlet_inventory(self.outlet_id)

    def delete(self, *args, **kwargs):
        outlet_id = self.outlet_id
        result = super().delete(*args, **kwargs)
        _refresh_outlet_inventory(outlet_id)
        return result


def _refresh_outlet_inventory(outlet_id):
    from django.db import transaction
    from apps.inventory.cache_utils import bump_inventory_cache
    try:
        bump_inventory_cache(outlet_id)
        transaction.on_commit(lambda: bump_inventory_cache(outlet_id))
    except Exception:
        pass        # a cache that cannot be reached must never stop a settings change


class MasterProductAlias(models.Model):
    """Stores OCR aliases for products (e.g., 'PARA 500' -> 'Paracetamol 500mg')."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    outlet = models.ForeignKey('core.Outlet', on_delete=models.CASCADE, related_name='product_aliases')
    product = models.ForeignKey(MasterProduct, on_delete=models.CASCADE, related_name='aliases')
    alias_name = models.CharField(max_length=255, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        db_table = 'inventory_masterproductalias'
        unique_together = ('outlet', 'alias_name')
        
    def __str__(self):
        return f"{self.alias_name} -> {self.product.name}"


class Batch(models.Model):
    """Stock batch tracking per outlet, with FEFO management."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    outlet = models.ForeignKey('core.Outlet', on_delete=models.CASCADE, related_name='batches')
    product = models.ForeignKey(MasterProduct, on_delete=models.SET_NULL, null=True, blank=True, related_name='batches')
    batch_no = models.CharField(max_length=100)
    mfg_date = models.DateField(null=True, blank=True)
    expiry_date = models.DateField()
    mrp = models.DecimalField(max_digits=10, decimal_places=2, help_text='Maximum Retail Price')
    ptr = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, help_text='Price to Retailer')
    pts = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, help_text='Price to Stockist')
    default_scheme = models.CharField(max_length=50, blank=True, null=True, help_text='Default scheme, e.g., 10+1')
    purchase_rate = models.DecimalField(max_digits=10, decimal_places=2, help_text='Cost price per pack')
    landing_rate = models.DecimalField(max_digits=10, decimal_places=2, help_text='Landing cost per pack', null=True, blank=True)
    pack_size = models.IntegerField(default=1, help_text='Number of units per pack (e.g., 10 tablets per strip)')
    pack_unit = models.CharField(max_length=50, default='tablet', help_text='Unit name (e.g., tablet, capsule, ml, etc.)')
    pack_type = models.CharField(max_length=20, choices=MasterProduct.PACK_TYPE_CHOICES)
    qty_strips = models.IntegerField(default=0, help_text='Number of full strips/packs')
    qty_loose = models.IntegerField(default=0, help_text='Number of loose units (< 1 pack)')
    opening_qty = models.DecimalField(
        max_digits=12, decimal_places=3,
        null=True, blank=True,
        help_text='Original quantity at time of import/creation. Never changes.'
    )
    rack_location = models.CharField(max_length=100, null=True, blank=True, help_text='Physical shelf/rack location')
    supplier = models.ForeignKey('purchases.Distributor', on_delete=models.SET_NULL, null=True, blank=True, related_name='supplied_batches',
                                 help_text='Who supplied this stock when there is NO posted purchase invoice for it (opening stock). A posted purchase always wins.')
    is_active = models.BooleanField(default=True)
    is_opening_stock = models.BooleanField(default=False, help_text='True if imported as opening stock (Marg migration)')
    created_at = models.DateTimeField(auto_now_add=True)

    objects = OutletFilteredManager()

    class Meta:
        db_table = 'inventory_batch'
        ordering = ['expiry_date', '-created_at']
        indexes = [
            models.Index(fields=['outlet', 'expiry_date']),
            models.Index(fields=['outlet', 'product', 'is_active']),
            models.Index(fields=['batch_no', 'outlet']),
            models.Index(fields=['product_id', 'expiry_date', 'ptr']),
        ]
        constraints = [
            models.CheckConstraint(check=models.Q(qty_strips__gte=0), name='batch_qty_strips_non_negative'),
            models.CheckConstraint(check=models.Q(qty_loose__gte=0), name='batch_qty_loose_non_negative'),
        ]

    def __str__(self):
        product_name = self.product.name if self.product else "Custom Product"
        return f"{product_name} - {self.batch_no} (Exp: {self.expiry_date})"

    def clean(self):
        """Validate that quantities never go below 0."""
        if self.qty_strips < 0:
            raise ValidationError({'qty_strips': 'Quantity cannot be negative'})
        if self.qty_loose < 0:
            raise ValidationError({'qty_loose': 'Loose quantity cannot be negative'})

    def save(self, *args, **kwargs):
        """Run validation before saving."""
        self.clean()
        super().save(*args, **kwargs)

    @property
    def total_stock(self):
        """Calculate total stock quantity (for reporting)."""
        pack_size = self.pack_size if self.pack_size else 1
        return (self.qty_strips * pack_size) + self.qty_loose

    @property
    def stock_value(self):
        """Calculate stock value at purchase rate."""
        pack_size = self.pack_size if self.pack_size else 1
        return float(self.purchase_rate) * (self.qty_strips + (self.qty_loose / pack_size))

    @property
    def mrp_value(self):
        """Calculate stock value at MRP."""
        pack_size = self.pack_size if self.pack_size else 1
        return float(self.mrp) * (self.qty_strips + (self.qty_loose / pack_size))


class StockLedger(models.Model):
    TXN_TYPES = [
        ('OPENING',          'Opening Stock'),
        ('PURCHASE_IN',      'Purchase In'),
        ('SALE_OUT',         'Sale Out'),
        ('PURCHASE_RETURN',  'Purchase Return'),
        ('SALE_RETURN',      'Sale Return'),
        ('ADJUSTMENT_IN',    'Adjustment In'),
        ('ADJUSTMENT_OUT',   'Adjustment Out'),
    ]

    id              = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    outlet          = models.ForeignKey('core.Outlet', on_delete=models.PROTECT,
                                        related_name='stock_ledger_entries')
    product         = models.ForeignKey('inventory.MasterProduct', on_delete=models.SET_NULL, null=True, blank=True,
                                        related_name='stock_ledger_entries')
    batch           = models.ForeignKey('inventory.Batch', on_delete=models.SET_NULL,
                                        null=True, blank=True,
                                        related_name='stock_ledger_entries')

    txn_type        = models.CharField(max_length=20, choices=TXN_TYPES)
    txn_date        = models.DateField()
    voucher_type    = models.CharField(max_length=50)   # "Purchase Invoice", "Sale Invoice", etc.
    voucher_number  = models.CharField(max_length=50, blank=True, default='')
    party_name      = models.CharField(max_length=200, blank=True, default='')  # snapshot

    # Source FK — content type pattern for any source model
    content_type    = models.ForeignKey('contenttypes.ContentType',
                                        on_delete=models.SET_NULL, null=True, blank=True)
    object_id       = models.UUIDField(null=True, blank=True)

    batch_number    = models.CharField(max_length=100, blank=True, default='')  # snapshot
    expiry_date     = models.DateField(null=True, blank=True)                   # snapshot

    qty_in          = models.DecimalField(max_digits=12, decimal_places=4, default=0)
    qty_out         = models.DecimalField(max_digits=12, decimal_places=4, default=0)
    rate            = models.DecimalField(max_digits=12, decimal_places=4, default=0)
    value_in        = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    value_out       = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    running_qty     = models.DecimalField(max_digits=12, decimal_places=4, default=0)
    running_value   = models.DecimalField(max_digits=14, decimal_places=2, default=0)

    created_at      = models.DateTimeField(auto_now_add=True)
    actor           = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)

    class Meta:
        ordering = ['txn_date', 'created_at']
        indexes = [
            models.Index(fields=['outlet', 'product', 'txn_date']),
            models.Index(fields=['outlet', 'batch', 'txn_date']),
            models.Index(fields=['outlet', 'product', 'batch']),
            # the Stock Ledger screen lists an outlet's movements newest first (and by date range): without this it
            # read the outlet's whole history on every page (migration 0032)
            models.Index(fields=['outlet', 'txn_date', 'created_at'], name='inv_sl_outlet_date_idx'),
        ]

    def __str__(self):
        return f"{self.txn_date} | {self.txn_type} | {self.product} | IN:{self.qty_in} OUT:{self.qty_out}"


class StockAdjustment(models.Model):
    ADJUSTMENT_TYPE_CHOICES = [
        ('EXPIRED', 'Expired'),
        ('DAMAGED', 'Damaged'),
        ('DESTROYED', 'Destroyed'),
        ('THEFT_LOSS', 'Theft/Loss'),
    ]
    STATUS_CHOICES = [
        ('PROPOSED', 'Proposed'),
        ('APPROVED', 'Approved'),
        ('INCLUDED_IN_EXPORT', 'Included in Export'),
    ]
    TRACEABILITY_STATUS_CHOICES = [
        ('FIFO_MATCHED', 'FIFO Matched'),
        ('NEEDS_REVIEW', 'Needs Review'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    outlet = models.ForeignKey('core.Outlet', on_delete=models.CASCADE, related_name='stock_adjustments')
    batch = models.ForeignKey('inventory.Batch', on_delete=models.CASCADE, related_name='stock_adjustments')
    source_ledger_entry = models.OneToOneField('inventory.StockLedger', on_delete=models.CASCADE, related_name='stock_adjustment', null=True, blank=True)
    adjustment_type = models.CharField(max_length=50, choices=ADJUSTMENT_TYPE_CHOICES)
    qty_strips = models.IntegerField(default=0)
    qty_loose = models.IntegerField(default=0)
    status = models.CharField(max_length=50, choices=STATUS_CHOICES, default='PROPOSED')
    traceability_status = models.CharField(max_length=50, choices=TRACEABILITY_STATUS_CHOICES, default='NEEDS_REVIEW')
    reason = models.TextField(blank=True, null=True)
    effective_date = models.DateField()
    gstr_reason_code = models.CharField(max_length=50, default='SECTION_17_5_H')
    target_gstr3b_table = models.CharField(max_length=50, default='4(B)(1)')

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def clean(self):
        if self.pk:
            try:
                orig = StockAdjustment.objects.get(pk=self.pk)
                if orig.status == 'INCLUDED_IN_EXPORT' and self.status != 'INCLUDED_IN_EXPORT':
                    raise ValidationError("Cannot modify an adjustment that has been included in an export.")
                if orig.status == 'INCLUDED_IN_EXPORT' and (
                    orig.qty_strips != self.qty_strips or
                    orig.qty_loose != self.qty_loose or
                    orig.batch_id != self.batch_id or
                    orig.adjustment_type != self.adjustment_type
                ):
                    raise ValidationError("Cannot modify fields of an adjustment included in an export.")
            except StockAdjustment.DoesNotExist:
                pass

    def save(self, *args, **kwargs):
        self.clean()
        super().save(*args, **kwargs)


class StockAdjustmentAllocation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    stock_adjustment = models.ForeignKey(StockAdjustment, on_delete=models.CASCADE, related_name='allocations')
    source_purchase_item = models.ForeignKey('purchases.PurchaseItem', on_delete=models.PROTECT, related_name='adjustment_allocations')
    allocated_qty = models.DecimalField(max_digits=12, decimal_places=3)
    taxable_value = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    reversed_igst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    reversed_cgst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    reversed_sgst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    reversed_cess_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    allocation_order = models.IntegerField(default=0)
    metadata = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['allocation_order']



class MargImportRun(models.Model):
    """
    One import of an outlet's Marg export through Settings -> Import from Marg (apps/inventory/marg_import/run.py).

    The uploaded files are kept (gzipped) so the import that is applied is exactly the one that was previewed. A run that
    finished (`done`) is also the outlet's proof of what the importer wrote: anything created at the outlet after it means
    the outlet works in MediFlow, and the importer refuses to replace its books from then on.
    """
    QUEUED, CHECKING, CHECKED, IMPORTING, DONE, FAILED = 'queued', 'checking', 'checked', 'importing', 'done', 'failed'
    STATUS_CHOICES = [(QUEUED, 'Waiting'), (CHECKING, 'Checking'), (CHECKED, 'Checked'), (IMPORTING, 'Importing'), (DONE, 'Imported'), (FAILED, 'Failed')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    outlet = models.ForeignKey('core.Outlet', on_delete=models.CASCADE, related_name='marg_imports')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)
    status = models.CharField(max_length=12, choices=STATUS_CHOICES, default=QUEUED)
    status_at = models.DateTimeField(default=timezone.now)     # when the status last changed: a run stuck in a busy state is failed
    error = models.TextField(blank=True, default='', help_text='Why the check or the import stopped, in plain words')

    company = models.CharField(max_length=255, blank=True, default='', help_text="Marg's company name in the files")
    stock_date = models.DateField(null=True, blank=True, help_text='The day of the stock report')
    files_sha256 = models.CharField(max_length=64, blank=True, default='')
    mode = models.CharField(max_length=20, default='full', help_text='full / stock (stock report only) / books (daybook, no stock) / update_stock (adds, deletes nothing)')
    reused = models.JSONField(default=dict, blank=True, help_text='Files not uploaded this time, taken from an earlier import: kind -> its date')
    master_gz = models.BinaryField(null=True, blank=True)
    daybook_gz = models.BinaryField(null=True, blank=True)
    stock_gz = models.BinaryField(null=True, blank=True)
    choices = models.JSONField(default=dict, blank=True, help_text="The user's choices where MediFlow and Marg differ, and corrections typed on the screen")
    differences = models.JSONField(default=list, blank=True, help_text='Every difference the last check found (served page by page)')
    answers_gz = models.BinaryField(null=True, blank=True, help_text="The shop's filled-in form, applied on every import")

    preview = models.JSONField(default=dict, blank=True, help_text='What the check found: totals before / after, problems')
    shop_form = models.BinaryField(null=True, blank=True)
    accountant_form = models.BinaryField(null=True, blank=True)
    report_xlsx = models.BinaryField(null=True, blank=True)

    checked_at = models.DateTimeField(null=True, blank=True)
    applied_at = models.DateTimeField(null=True, blank=True)
    applied_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')

    class Meta:
        db_table = 'inventory_margimportrun'
        ordering = ['-created_at']
        indexes = [models.Index(fields=['outlet', '-created_at'], name='inv_margimport_outlet_idx')]

    def __str__(self):
        return f'Marg import {self.company} -> {self.outlet_id} ({self.status})'


class ExpiryChallan(models.Model):
    """
    Permanent archive of expired / damaged / returned stock removed from inventory (retained 1+ year).
    Holds a frozen snapshot of the outlet, distributor, and GST totals for Marg-style Expiry Challan printing.
    """
    KIND_RETURN = 'RETURN'
    KIND_WRITEOFF = 'WRITEOFF'
    KIND_CHOICES = [(KIND_RETURN, 'Return Challan'), (KIND_WRITEOFF, 'Stock Write-off')]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    outlet = models.ForeignKey('core.Outlet', on_delete=models.CASCADE, related_name='expiry_challans')
    challan_no = models.CharField(max_length=50)
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default=KIND_WRITEOFF)
    adjustment_type = models.CharField(max_length=20, default='EXPIRED')
    challan_date = models.DateField(default=timezone.now)

    distributor = models.ForeignKey(
        'purchases.Distributor', null=True, blank=True, on_delete=models.SET_NULL, related_name='expiry_challans'
    )
    distributor_name = models.CharField(max_length=255, blank=True, default='')
    distributor_address = models.TextField(blank=True, default='')
    distributor_phone = models.CharField(max_length=30, blank=True, default='')
    distributor_gstin = models.CharField(max_length=20, blank=True, default='')
    distributor_dl_no = models.CharField(max_length=100, blank=True, default='')

    subtotal = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    discount_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    cgst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    sgst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    igst_amount = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    round_off = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    grand_total = models.DecimalField(max_digits=14, decimal_places=2, default=0)
    notes = models.TextField(blank=True, default='')

    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-challan_date', '-created_at']
        constraints = [
            models.UniqueConstraint(fields=['outlet', 'challan_no'], name='uniq_expiry_challan_per_outlet'),
        ]
        indexes = [
            models.Index(fields=['outlet', '-challan_date'], name='inv_expchallan_outlet_date_idx'),
            models.Index(fields=['outlet', 'distributor'], name='inv_expchallan_outlet_dist_idx'),
        ]

    def __str__(self):
        return f'{self.challan_no} ({self.kind})'


class ExpiryChallanItem(models.Model):
    """Frozen line-item snapshot for an ExpiryChallan (preserved even if the batch or product changes later)."""
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    challan = models.ForeignKey(ExpiryChallan, on_delete=models.CASCADE, related_name='items')
    batch = models.ForeignKey('inventory.Batch', null=True, blank=True, on_delete=models.SET_NULL, related_name='expiry_challan_items')
    stock_adjustment = models.ForeignKey(
        'inventory.StockAdjustment', null=True, blank=True, on_delete=models.SET_NULL, related_name='expiry_challan_items'
    )

    product_name = models.CharField(max_length=255)
    mfg_name = models.CharField(max_length=255, blank=True, default='')
    pack_label = models.CharField(max_length=50, blank=True, default='')
    hsn_code = models.CharField(max_length=20, blank=True, default='')
    batch_no = models.CharField(max_length=100)
    expiry_date = models.DateField()

    source_bill_no = models.CharField(max_length=100, blank=True, default='')
    source_bill_date = models.DateField(null=True, blank=True)

    qty_strips = models.IntegerField(default=0)
    qty_loose = models.IntegerField(default=0)
    pack_size = models.IntegerField(default=1)
    free_qty = models.IntegerField(default=0)
    packs = models.DecimalField(max_digits=12, decimal_places=3, default=0)

    mrp = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    rate = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    discount_pct = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    taxable_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    cgst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    sgst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    igst_amount = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    line_total = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    class Meta:
        ordering = ['id']

    def __str__(self):
        return f'{self.product_name} ({self.batch_no})'
