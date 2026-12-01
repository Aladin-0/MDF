import django.db.models.deletion
import django.utils.timezone
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('core', '0017_taxslab_40_percent'),
        ('inventory', '0034_marg_import_update_mode'),
        ('purchases', '0022_scantrainingsample'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='ExpiryChallan',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('challan_no', models.CharField(max_length=50)),
                ('kind', models.CharField(choices=[('RETURN', 'Return Challan'), ('WRITEOFF', 'Stock Write-off')], default='WRITEOFF', max_length=20)),
                ('adjustment_type', models.CharField(default='EXPIRED', max_length=20)),
                ('challan_date', models.DateField(default=django.utils.timezone.now)),
                ('distributor_name', models.CharField(blank=True, default='', max_length=255)),
                ('distributor_address', models.TextField(blank=True, default='')),
                ('distributor_phone', models.CharField(blank=True, default='', max_length=30)),
                ('distributor_gstin', models.CharField(blank=True, default='', max_length=20)),
                ('distributor_dl_no', models.CharField(blank=True, default='', max_length=100)),
                ('subtotal', models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ('discount_amount', models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ('cgst_amount', models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ('sgst_amount', models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ('igst_amount', models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ('round_off', models.DecimalField(decimal_places=2, default=0, max_digits=8)),
                ('grand_total', models.DecimalField(decimal_places=2, default=0, max_digits=14)),
                ('notes', models.TextField(blank=True, default='')),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('created_by', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to=settings.AUTH_USER_MODEL)),
                ('distributor', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='expiry_challans', to='purchases.distributor')),
                ('outlet', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='expiry_challans', to='core.outlet')),
            ],
            options={
                'ordering': ['-challan_date', '-created_at'],
            },
        ),
        migrations.CreateModel(
            name='ExpiryChallanItem',
            fields=[
                ('id', models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ('product_name', models.CharField(max_length=255)),
                ('mfg_name', models.CharField(blank=True, default='', max_length=255)),
                ('pack_label', models.CharField(blank=True, default='', max_length=50)),
                ('hsn_code', models.CharField(blank=True, default='', max_length=20)),
                ('batch_no', models.CharField(max_length=100)),
                ('expiry_date', models.DateField()),
                ('source_bill_no', models.CharField(blank=True, default='', max_length=100)),
                ('source_bill_date', models.DateField(blank=True, null=True)),
                ('qty_strips', models.IntegerField(default=0)),
                ('qty_loose', models.IntegerField(default=0)),
                ('pack_size', models.IntegerField(default=1)),
                ('free_qty', models.IntegerField(default=0)),
                ('packs', models.DecimalField(decimal_places=3, default=0, max_digits=12)),
                ('mrp', models.DecimalField(decimal_places=2, default=0, max_digits=10)),
                ('rate', models.DecimalField(decimal_places=2, default=0, max_digits=10)),
                ('discount_pct', models.DecimalField(decimal_places=2, default=0, max_digits=5)),
                ('gst_rate', models.DecimalField(decimal_places=2, default=0, max_digits=5)),
                ('taxable_amount', models.DecimalField(decimal_places=2, default=0, max_digits=12)),
                ('cgst_amount', models.DecimalField(decimal_places=2, default=0, max_digits=12)),
                ('sgst_amount', models.DecimalField(decimal_places=2, default=0, max_digits=12)),
                ('igst_amount', models.DecimalField(decimal_places=2, default=0, max_digits=12)),
                ('line_total', models.DecimalField(decimal_places=2, default=0, max_digits=12)),
                ('batch', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='expiry_challan_items', to='inventory.batch')),
                ('challan', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='items', to='inventory.expirychallan')),
                ('stock_adjustment', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='expiry_challan_items', to='inventory.stockadjustment')),
            ],
            options={
                'ordering': ['id'],
            },
        ),
        migrations.AddConstraint(
            model_name='expirychallan',
            constraint=models.UniqueConstraint(fields=('outlet', 'challan_no'), name='uniq_expiry_challan_per_outlet'),
        ),
        migrations.AddIndex(
            model_name='expirychallan',
            index=models.Index(fields=['outlet', '-challan_date'], name='inv_expchallan_outlet_date_idx'),
        ),
        migrations.AddIndex(
            model_name='expirychallan',
            index=models.Index(fields=['outlet', 'distributor'], name='inv_expchallan_outlet_dist_idx'),
        ),
    ]
