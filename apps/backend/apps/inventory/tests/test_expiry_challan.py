from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from rest_framework.test import APIClient

from apps.accounts.tests.factories import OutletFactory, StaffFactory
from apps.inventory.models import Batch, ExpiryChallan, MasterProduct
from apps.purchases.models import Distributor, PurchaseInvoice, PurchaseItem

PASSWORD = 'Secret#123'


@pytest.fixture
def setup_outlet(db):
    outlet = OutletFactory(state_code='27', gstin='27AABCU9603R1ZM', drug_license_no='20-612209/21-612210')
    manager = StaffFactory(outlet=outlet, role='manager', is_active=True)
    manager.set_password(PASSWORD)
    manager.save()
    cashier = StaffFactory(outlet=outlet, role='billing_staff', is_active=True)
    cashier.set_password(PASSWORD)
    cashier.save()

    dist = Distributor.objects.create(
        outlet=outlet, name='M/S AADINATH AGENCY', gstin='27BAUPC0161M1ZH',
        drug_license_no='20-33174 21-33175', phone='2402400230', address='SAMARTH NAGAR', city='AURANGABAD', state_code='27',
    )
    p1 = MasterProduct.objects.create(
        name='CAFNEON-2ML INJ', manufacturer='NEON', pack_type='ampoule', pack_size=1, pack_unit='2ML',
        hsn_code='3004', gst_rate=D('5.00'), mrp=D('525.94'),
    )
    p2 = MasterProduct.objects.create(
        name='VANKING 1GM', manufacturer='NEON', pack_type='vial', pack_size=1, pack_unit='1',
        hsn_code='3004', gst_rate=D('12.00'), mrp=D('493.60'),
    )
    b1 = Batch.objects.create(
        outlet=outlet, product=p1, batch_no='2571040', expiry_date=date.today() - timedelta(days=30),
        mrp=D('525.94'), purchase_rate=D('197.00'), landing_rate=D('197.00'),
        pack_size=1, pack_unit='2ML', pack_type='ampoule', qty_strips=2, qty_loose=0, is_active=True,
    )
    b2 = Batch.objects.create(
        outlet=outlet, product=p2, batch_no='346117', expiry_date=date.today() - timedelta(days=10),
        mrp=D('493.60'), purchase_rate=D('149.00'), landing_rate=D('149.00'),
        pack_size=1, pack_unit='1', pack_type='vial', qty_strips=3, qty_loose=0, is_active=True,
    )
    inv1 = PurchaseInvoice.objects.create(
        outlet=outlet, distributor=dist, invoice_no='AA-03505', invoice_date=date(2024, 10, 15),
        status='POSTED', subtotal=D('394.00'), grand_total=D('413.70'),
    )
    PurchaseItem.objects.create(
        invoice=inv1, product=p1, batch=b1, batch_no='2571040', expiry_date=b1.expiry_date,
        qty=2, rate=D('197.00'), mrp=D('525.94'), gst_rate=D('5.00'), taxable_amount=D('394.00'), total_amount=D('413.70'),
    )
    inv2 = PurchaseInvoice.objects.create(
        outlet=outlet, distributor=dist, invoice_no='AA-03880', invoice_date=date(2023, 11, 23),
        status='POSTED', subtotal=D('447.00'), grand_total=D('500.64'),
    )
    PurchaseItem.objects.create(
        invoice=inv2, product=p2, batch=b2, batch_no='346117', expiry_date=b2.expiry_date,
        qty=3, rate=D('149.00'), mrp=D('493.60'), gst_rate=D('12.00'), taxable_amount=D('447.00'), total_amount=D('500.64'),
    )
    mc = APIClient()
    mc.force_authenticate(user=manager)
    cc = APIClient()
    cc.force_authenticate(user=cashier)
    return outlet, manager, cashier, dist, b1, b2, mc, cc


@pytest.mark.django_db
def test_create_multi_bill_expiry_return_challan_and_1_year_archive(setup_outlet):
    outlet, _, _, dist, b1, b2, mc, cc = setup_outlet

    # Cashier cannot create a challan
    r_forbid = cc.post(f'/api/v1/inventory/expiry/challans/?outletId={outlet.id}', {
        'password': PASSWORD, 'distributorId': str(dist.id),
        'items': [{'batchId': str(b1.id)}],
    }, format='json')
    assert r_forbid.status_code == 403

    # Manager creates ONE return challan spanning two different purchase bills (AA-03505 & AA-03880)
    r = mc.post(f'/api/v1/inventory/expiry/challans/?outletId={outlet.id}', {
        'password': PASSWORD,
        'distributorId': str(dist.id),
        'notes': 'Exp. Goods Not For Re-Use',
        'items': [{'batchId': str(b1.id)}, {'batchId': str(b2.id)}],
    }, format='json')
    assert r.status_code == 201, r.json()
    data = r.json()
    assert data['kind'] == 'RETURN'
    assert data['challanNo'].startswith('EXP-')
    assert data['distributor']['name'] == 'M/S AADINATH AGENCY'
    assert len(data['items']) == 2
    bills = {it['batchNo']: it['sourceBillNo'] for it in data['items']}
    assert bills == {'2571040': 'AA-03505', '346117': 'AA-03880'}

    # Stock is written off atomically
    b1.refresh_from_db(); b2.refresh_from_db()
    assert b1.qty_strips == 0 and b2.qty_strips == 0

    # GST slab summary has 5% and 12% rows
    slabs = {s['rate']: s for s in data['gstSlabs']}
    assert slabs[5.0]['taxable'] == 394.0
    assert slabs[12.0]['taxable'] == 447.0

    # 1-year archive listing finds it by challanNo, product, or source bill no
    lst = mc.get(f'/api/v1/inventory/expiry/challans/?outletId={outlet.id}&q=AA-03880').json()
    assert len(lst['data']) == 1
    assert lst['data'][0]['challanNo'] == data['challanNo']
    assert 'grandTotal' in lst['data'][0]

    # Cashier without view_purchase_rates sees the record without cost figures
    clst = cc.get(f'/api/v1/inventory/expiry/challans/?outletId={outlet.id}').json()
    assert len(clst['data']) == 1
    assert 'grandTotal' not in clst['data'][0]


@pytest.mark.django_db
def test_remove_stock_bulk_also_archives_writeoff_challan(setup_outlet):
    outlet, _, _, _, b1, _, mc, _ = setup_outlet
    r = mc.post(f'/api/v1/inventory/expiry/remove/?outletId={outlet.id}', {
        'password': PASSWORD,
        'type': 'EXPIRED',
        'reason': 'Shelf cleanup',
        'items': [{'batchId': str(b1.id), 'qtyStrips': 1}],
    }, format='json')
    assert r.status_code == 200, r.json()
    ch = ExpiryChallan.objects.get(outlet=outlet, kind='WRITEOFF')
    assert ch.items.count() == 1
    assert ch.items.first().source_bill_no == 'AA-03505'
