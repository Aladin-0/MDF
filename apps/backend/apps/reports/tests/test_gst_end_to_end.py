"""
GST from the counter to the return, through the live endpoints. Each test states a rule that was broken:
the POS never fed GSTR-1 / GSTR-3B, returns and purchases were missing, an edit turned IGST into CGST + SGST,
a one-strip return reversed the whole bill in the books, and the GSTR-3B workbook was written one column to the left.
"""
import datetime
import io
from decimal import Decimal

import openpyxl
import pytest
from django.core.management import call_command
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.models import JournalEntry, JournalLine, Ledger, LedgerGroup
from apps.accounts.tests.factories import CustomerFactory, StaffFactory
from apps.billing.models import SaleInvoice, SaleItem
from apps.billing.tests.test_gst_rate_never_blocks import bill, line, make_world
from apps.core.gst_state import code_from_state, decide_supply
from apps.purchases.models import Distributor
from apps.purchases.services import atomic_purchase_save
from apps.reports.models import GSTTransactionSnapshot

D = Decimal
AUGUST = {'start_date': '2026-08-01', 'end_date': '2026-08-31'}


def world(customer_state='Gujarat', **customer):
    outlet, staff, batches, client = make_world(n_products=1)
    outlet.state, outlet.gstin = 'Maharashtra', '27ABCDE1234F1Z5'
    outlet.save()
    call_command('seed_ledgers', outlet_id=str(outlet.id))
    product = batches[0].product
    product.hsn_code = '2202'
    product.save(update_fields=['hsn_code'])
    buyer = CustomerFactory(outlet=outlet, state=customer_state, **customer)
    group, _ = LedgerGroup.objects.get_or_create(outlet=outlet, name='Sundry Debtors', defaults={'nature': 'asset'})
    Ledger.objects.create(outlet=outlet, name=f'{buyer.name} Ledger', group=group, linked_customer=buyer)
    return outlet, staff, batches[0], client, buyer


def sell(outlet, staff, batch, client, buyer=None, packs=10, on='2026-08-01T10:00:00'):
    body = bill(outlet, staff, [line(batch, packs)])
    body['invoiceDate'] = on
    if buyer is not None:
        body['customerId'] = str(buyer.id)
    r = client.post(reverse('sale-list-create'), body, format='json')
    assert r.status_code == 201, r.content
    return SaleInvoice.objects.get(id=r.data['id'])


def summary(client, **params):
    r = client.get('/api/v1/gst/summary/', params or AUGUST)
    assert r.status_code == 200, r.content
    return r.json()


def journal_total(entry, name_part, side):
    return sum((getattr(l, f'{side}_amount') for l in entry.lines.all() if name_part.upper() in l.ledger.name.upper()), D('0'))


# ── one inter-state rule ─────────────────────────────────────────────────────

@pytest.mark.parametrize('text,code', [('Gujarat', '24'), (' gujarat ', '24'), ('24-Gujarat', '24'), ('24', '24'),
                                       ('Orissa', '21'), ('Jammu and Kashmir', '01'), ('Narnia', ''), ('', ''), (None, '')])
def test_a_state_is_read_however_it_is_typed(text, code):
    assert code_from_state(text) == code


@pytest.mark.django_db
def test_the_gstin_wins_and_state_code_is_never_read():
    outlet, _, _, _, _ = world()
    by_gstin = CustomerFactory(outlet=outlet, state='Maharashtra', gstin='29ABCDE1234F1Z5', state_code='27')
    assert decide_supply(outlet, by_gstin) == (True, '29', '29')
    local = CustomerFactory(outlet=outlet, state='', state_code='29')
    assert decide_supply(outlet, local).interstate is False


@pytest.mark.django_db
def test_a_party_known_only_by_its_ledger_state_is_billed_igst():
    outlet, staff, batch, client, buyer = world(customer_state='')
    Ledger.objects.filter(linked_customer=buyer).update(state='Gujarat')
    invoice = sell(outlet, staff, batch, client, buyer)
    assert invoice.igst_amount > 0 and invoice.cgst_amount == 0
    assert invoice.is_interstate is True and invoice.place_of_supply == '24'


# ── create, edit, report ─────────────────────────────────────────────────────

@pytest.mark.django_db
def test_a_pos_bill_reaches_gstr1_and_3b_with_its_hsn_and_leaves_when_cancelled():
    outlet, staff, batch, client, buyer = world()
    invoice = sell(outlet, staff, batch, client, buyer, on='2026-08-31T23:30:00')       # the last day counts
    assert SaleItem.objects.get(invoice=invoice).hsn_code == '2202'

    data = summary(client)
    assert data['gstr3b']['outward_tax']['igst'] == pytest.approx(float(invoice.igst_amount))
    assert data['gstr1']['b2cs_total'] == pytest.approx(float(invoice.taxable_amount))

    export = client.get(reverse('gst-export', args=['082026', 'gstr1_json']))
    assert export.status_code == 200
    payload = export.json()
    assert [h['hsn_sc'] for h in payload['hsn']['data']] == ['2202']
    assert '_metadata' not in payload

    again = bill(outlet, staff, [line(batch, 4)])
    again.update({'customerId': str(buyer.id), 'cashPaid': again['grandTotal'], 'invoiceDate': '2026-08-31T23:40:00',
                  'revisionAction': 'cancel_and_reissue', 'revisionReasonCode': 'MISTAKE', 'revisionReasonText': 'entered by mistake'})
    r = client.post(reverse('sale-revise', args=[invoice.id]), again, format='json')
    assert r.status_code == 200, r.content
    replacement = SaleInvoice.objects.get(outlet=outlet, is_cancelled=False)
    # only the replacement is in the return: the cancelled bill used to stay beside it (double sales)
    assert summary(client)['gstr3b']['outward_tax']['total'] == pytest.approx(float(replacement.igst_amount))


@pytest.mark.django_db
def test_editing_an_interstate_bill_keeps_igst_and_updates_the_return():
    outlet, staff, batch, client, buyer = world()
    invoice = sell(outlet, staff, batch, client, buyer)
    assert summary(client)['gstr3b']['outward_tax']['igst'] > 0

    body = bill(outlet, staff, [line(batch, 5)])
    body.update({'customerId': str(buyer.id), 'cashPaid': body['grandTotal'], 'revisionReasonCode': 'CORRECTION',
                 'revisionReasonText': 'quantity was wrong'})
    r = client.put(reverse('sale-detail', args=[invoice.id]), body, format='json')
    assert r.status_code == 200, r.content

    invoice.refresh_from_db()
    item = invoice.items.get()
    assert invoice.cgst_amount == 0 and invoice.sgst_amount == 0 and invoice.igst_amount > 0
    assert item.igst_amount == invoice.igst_amount == item.gst_amount
    assert summary(client)['gstr3b']['outward_tax']['igst'] == pytest.approx(float(invoice.igst_amount))


# ── returns ──────────────────────────────────────────────────────────────────

def give_back(client, outlet, invoice, packs, rate, mode='cash', on='2026-08-02'):
    item = invoice.items.get()
    return client.post(reverse('sales-return-create'), {
        'outletId': str(outlet.id), 'originalSaleId': str(invoice.id), 'returnDate': on, 'reason': 'damaged',
        'refundMode': mode,
        'items': [{'saleItemId': str(item.id), 'batchId': str(item.batch_id), 'qtyReturned': packs, 'returnRate': str(rate)}],
    }, format='json')


@pytest.mark.django_db
def test_returning_one_pack_takes_back_one_pack_in_the_books_and_in_the_return():
    outlet, staff, batch, client, buyer = world(customer_state='Maharashtra')
    invoice = sell(outlet, staff, batch, client, buyer)                      # 10 x 100.00 at 18%
    r = give_back(client, outlet, invoice, 1, '100')
    assert r.status_code in (200, 201), r.content

    note = JournalEntry.objects.get(outlet=outlet, source_type='RETURN')
    assert journal_total(note, 'SALE', 'debit') == D('84.75')
    assert journal_total(note, 'CGST', 'debit') + journal_total(note, 'SGST', 'debit') == D('15.25')
    assert sum(l.credit_amount for l in note.lines.all()) == D('100.00')
    assert not JournalEntry.objects.filter(source_type='RETURN', source_id=invoice.id).exists()

    outward = summary(client)['gstr3b']['sup_details']['osup_det']
    assert outward['txval'] == pytest.approx(float(invoice.taxable_amount) - 84.75)
    assert outward['camt'] + outward['samt'] == pytest.approx(float(invoice.cgst_amount + invoice.sgst_amount) - 15.25)


@pytest.mark.django_db
def test_a_return_cannot_refund_more_than_was_billed():
    outlet, staff, batch, client, buyer = world(customer_state='Maharashtra')
    invoice = sell(outlet, staff, batch, client, buyer)
    r = give_back(client, outlet, invoice, 1, '1000')
    assert r.status_code == 400
    assert not JournalEntry.objects.filter(source_type='RETURN').exists()


# ── purchases ────────────────────────────────────────────────────────────────

def purchase(outlet, staff, product, *, gstin='27PQRST5678G1Z2', rates=(18,), cess=0, number='P-1'):
    group, _ = LedgerGroup.objects.get_or_create(outlet=outlet, name='Sundry Creditors', defaults={'nature': 'liability'})
    supplier = Distributor.objects.create(outlet=outlet, name=f'Supplier {number}', gstin=gstin)
    ledger = Ledger.objects.create(outlet=outlet, name=f'{supplier.name} Ledger', group=group, linked_distributor=supplier,
                                   gstin=gstin)
    lines, tax = [], D('0')
    for i, rate in enumerate(rates):
        gst = D(rate) * 10
        tax += gst
        lines.append({'masterProductId': str(product.id), 'batchNo': f'{number}-{i}', 'expiryDate': '2028-12-31T00:00:00Z',
                      'qty': 10, 'actualQty': 10, 'pkg': 1, 'purchaseRate': 100, 'mrp': 200, 'saleRate': 180, 'ptr': 100, 'pts': 95,
                      'gstRate': rate, 'taxableAmount': 1000, 'gstAmount': float(gst), 'cessAmount': cess,
                      'totalAmount': float(1000 + gst + cess)})
    taxable, cess_total = 1000 * len(rates), cess * len(rates)
    total = float(taxable + tax + cess_total)
    return atomic_purchase_save(
        {'outletId': str(outlet.id), 'partyLedgerId': str(ledger.id), 'invoiceNo': number, 'invoiceDate': '2026-08-10T00:00:00Z',
         'purchaseType': 'credit', 'subtotal': taxable, 'discountAmount': 0, 'taxableAmount': taxable, 'gstAmount': float(tax),
         'cessAmount': cess_total, 'grandTotal': total, 'items': lines}, str(outlet.id), str(staff.id))


@pytest.mark.django_db
def test_a_purchase_gives_input_tax_credit():
    outlet, staff, batch, client, _ = world()
    purchase(outlet, staff, batch.product, rates=(18,))
    data = summary(client)
    assert data['gstr3b']['net_itc'] == {'igst': 0, 'cgst': 90.0, 'sgst': 90.0, 'total': 180.0}


@pytest.mark.django_db
def test_mixed_rates_and_cess_are_booked_per_rate():
    outlet, staff, batch, client, _ = world()
    invoice = purchase(outlet, staff, batch.product, rates=(5, 18), cess=12, number='P-2')
    entry = JournalEntry.objects.get(source_type='PURCHASE', source_id=invoice.id)
    names = {l.ledger.name.upper(): l.debit_amount for l in entry.lines.all() if l.debit_amount}
    assert names.get('CGST INPUT 2.5%') == D('25.00') and names.get('CGST INPUT 9%') == D('90.00'), names
    assert any('CESS' in n and v == D('24.00') for n, v in names.items()), names


@pytest.mark.django_db
def test_an_out_of_state_supplier_is_igst_in_books_and_credit():
    outlet, staff, batch, client, _ = world()
    invoice = purchase(outlet, staff, batch.product, gstin='24ABCDE1234F1Z5', number='P-3')
    entry = JournalEntry.objects.get(source_type='PURCHASE', source_id=invoice.id)
    assert journal_total(entry, 'IGST', 'debit') == D('180.00')
    assert summary(client)['gstr3b']['net_itc']['igst'] == 180.0


# ── exports, access, rebuild ─────────────────────────────────────────────────

@pytest.mark.django_db
def test_gstr3b_workbook_figures_are_under_their_own_headings():
    outlet, staff, batch, client, buyer = world(customer_state='Maharashtra')
    invoice = sell(outlet, staff, batch, client, buyer)
    r = client.get(reverse('gst-export-gstr3b-excel', args=['082026']))
    assert r.status_code == 200, r.content[:500]
    sheet = openpyxl.load_workbook(io.BytesIO(r.content), data_only=False)['GSTR-3B']
    assert str(sheet['B11'].value).startswith('(a)')                         # the row label survives
    assert float(sheet['C11'].value) == pytest.approx(float(invoice.taxable_amount))
    assert float(sheet['D11'].value) == 0
    assert float(sheet['E11'].value) == pytest.approx(float(invoice.cgst_amount))
    assert sheet['F11'].value == '=E11'


@pytest.mark.django_db
def test_the_3b_json_downloads_and_needs_the_export_right():
    outlet, staff, batch, client, buyer = world()
    sell(outlet, staff, batch, client, buyer)
    assert client.get(reverse('gst-export', args=['082026', 'gstr3b_json'])).status_code == 200

    reader = StaffFactory(outlet=outlet, role='billing_staff', can_access_reports=True, can_export_gst=False)
    other = APIClient()
    other.force_authenticate(user=reader)
    for name, args in [('gst-export', ['082026', 'gstr1_json']), ('gst-export-gstr1-excel', ['082026']),
                       ('gst-export-gstr3b-excel', ['082026'])]:
        assert other.get(reverse(name, args=args)).status_code == 403, name


@pytest.mark.django_db
def test_old_rows_change_only_when_the_rebuild_is_applied():
    outlet, staff, batch, client, buyer = world()
    invoice = sell(outlet, staff, batch, client, buyer)
    summary(client)
    SaleInvoice.objects.filter(pk=invoice.pk).update(is_cancelled=True)      # as older code left it: row not dropped
    args = ['rebuild_gst_snapshots', '--outlet', str(outlet.id), '--from', '2026-08-01', '--to', '2026-08-31']

    out = io.StringIO()
    call_command(*args, stdout=out)
    assert 'Dry run' in out.getvalue() and 'remove' in out.getvalue()
    assert GSTTransactionSnapshot.objects.filter(document_id=invoice.id).count() == 1

    call_command(*args, '--apply', stdout=io.StringIO())
    assert not GSTTransactionSnapshot.objects.filter(document_id=invoice.id).exists()


# ── reconciliation and access ────────────────────────────────────────────────

@pytest.mark.django_db
def test_a_purchase_that_agrees_with_gstr2b_is_matched_also_after_an_unchanged_resync():
    from apps.gst.services.reconciliation import run_advisory_reconciliation
    from apps.reports.models import GSTR2BData, GSTR2BImportJob, ITCReconciliationResult
    outlet, staff, batch, client, _ = world()
    purchase(outlet, staff, batch.product, number='P-9')
    synced = GSTR2BImportJob.objects.create(outlet=outlet, gstin=outlet.gstin, period='082026', status='COMPLETED')
    GSTR2BData.objects.create(outlet=outlet, import_job=synced, period='082026', supplier_gstin='27PQRST5678G1Z2',
                              invoice_number='P-9', invoice_date=datetime.date(2026, 8, 10), taxable_value=D('1000'),
                              cgst=D('90'), sgst=D('90'), document_type='B2B')
    # syncing again finds nothing new: that job has no rows of its own
    GSTR2BImportJob.objects.create(outlet=outlet, gstin=outlet.gstin, period='082026', status='NO_CHANGE', reused_from_job=synced)

    run = run_advisory_reconciliation('082026', str(outlet.id), outlet.gstin)
    assert [r.match_status for r in ITCReconciliationResult.objects.filter(run=run)] == ['MATCHED']


@pytest.mark.django_db
def test_the_2a_endpoint_only_reads_your_own_gstin():
    outlet, _, _, client, _ = world()
    r = client.post('/api/v1/reports/gstr2a/', {'gstin': '29ZZZZZ9999Z1Z9', 'from': '2026-08-01', 'to': '2026-08-31'}, format='json')
    assert r.status_code == 403, r.content


@pytest.mark.django_db
def test_a_missing_gst_portal_session_does_not_look_like_a_logout(monkeypatch):
    import apps.gst.views as gst_views
    monkeypatch.setattr(gst_views, 'is_sandbox_allowed', lambda user, outlet: (True, ''))
    outlet, _, _, client, _ = world()
    r = client.post(reverse('gstr2b-sync'), {'period': '082026'}, format='json')
    assert r.status_code == 409 and r.json()['code'] == 'OTP_REQUIRED', r.content


# ── every report over a month that has all four kinds of document ────────────

@pytest.mark.django_db
def test_every_gst_screen_and_download_opens_with_sales_returns_and_purchases():
    outlet, staff, batch, client, buyer = world(customer_state='Gujarat', gstin='24ABCDE1234F1Z5')
    today = datetime.date.today()
    period = today.strftime('%m%Y')
    invoice = sell(outlet, staff, batch, client, buyer, on=f'{today.isoformat()}T10:00:00')
    walk_in = sell(outlet, staff, batch, client, packs=2, on=f'{today.isoformat()}T11:00:00')
    for bill_, mode in ((invoice, 'credit_note'), (walk_in, 'cash')):
        r = give_back(client, outlet, bill_, 1, '100', mode, on=today.isoformat())
        assert r.status_code in (200, 201), r.content

    periods = client.get('/api/v1/gst/periods/')
    assert periods.status_code == 200, periods.content
    assert period in [p['period'] for p in periods.json()]

    month = {'start_date': today.replace(day=1).isoformat(), 'end_date': today.isoformat()}
    assert summary(client, **month)['gstr1']['cdnr_total'] > 0
    for url in (reverse('gst-export', args=[period, 'gstr1_json']), reverse('gst-export', args=[period, 'gstr3b_json']),
                reverse('gst-export-gstr1-excel', args=[period]), reverse('gst-export-gstr3b-excel', args=[period]),
                reverse('gst-export-ca-working-paper', args=[period]), f'/api/v1/gst/gstr1-invoices/',
                reverse('gstr1-validate', args=[period]), reverse('gstr2a-warning', args=[period])):
        r = client.get(url)
        assert r.status_code == 200, (url, r.content[:600])

    note = client.get(reverse('gst-export', args=[period, 'gstr1_json'])).json()['cdnr'][0]['nt'][0]
    assert note['val'] == pytest.approx(100.0)
    assert note['itms'][0]['itm_det']['iamt'] == pytest.approx(15.25)


@pytest.mark.django_db
def test_a_purchase_return_reduces_the_credit_and_posts_igst_for_an_out_of_state_supplier():
    from apps.accounts.services import DebitNoteService
    outlet, staff, batch, client, _ = world()
    invoice = purchase(outlet, staff, batch.product, gstin='24ABCDE1234F1Z5', number='P-4')
    item = invoice.items.get()
    note = DebitNoteService.create(
        str(outlet.id), str(staff.id),
        {'distributor_id': str(invoice.distributor_id), 'purchase_invoice_id': str(invoice.id), 'date': datetime.date(2026, 8, 12),
         'reason': 'damaged', 'subtotal': 100, 'gst_amount': 18, 'total_amount': 118,
         'items': [{'batch_id': str(item.batch_id), 'product_name': 'x', 'qty': 1, 'rate': 100, 'gst_rate': 18, 'total': 118}]})
    entry = JournalEntry.objects.get(source_type='RETURN', source_id=note.id)
    assert journal_total(entry, 'IGST', 'credit') == D('18.00')
    assert summary(client)['gstr3b']['net_itc']['igst'] == pytest.approx(180.0 - 18.0)


# ── documents as the Marg import writes them ─────────────────────────────────

def imported_books(outlet, staff, batch, *, igst_booked=False, supplier_gstin='27MARGS1234A1Z5'):
    """A sale, a purchase, both kinds of return and a line-less bill, built the way `marg_import/books.py` builds them."""
    from apps.accounts.models import DebitNote, DebitNoteItem
    from apps.billing.models import SalesReturn, SalesReturnItem
    from apps.purchases.models import PurchaseInvoice, PurchaseItem

    day = datetime.date(2026, 8, 5)
    noon = datetime.datetime(2026, 8, 5, 12)
    product = batch.product                                                   # 18%
    supplier = Distributor.objects.create(outlet=outlet, name='Marg Supplier', state='Maharashtra', state_code='27',
                                          gstin=supplier_gstin)
    group, _ = LedgerGroup.objects.get_or_create(outlet=outlet, name='Duties & Taxes', defaults={'nature': 'liability'})

    sale, = SaleInvoice.objects.bulk_create([SaleInvoice(
        outlet=outlet, invoice_no='M-1', invoice_date=noon, billed_by=staff, sale_type='RETAIL', billing_basis='MRP',
        subtotal=1000, taxable_amount=1000, cgst_amount=90, sgst_amount=90, grand_total=1180, payment_mode='cash',
        cash_paid=1180, amount_paid=1180)])
    SaleItem.objects.bulk_create([SaleItem(
        invoice=sale, batch=batch, product_name=product.name, pack_size=1, pack_unit='piece', schedule_type='OTC',
        batch_no='M', expiry_date=datetime.date(2028, 1, 1), mrp=118, sale_rate=118, rate=100, qty_strips=10, qty_loose=0,
        gst_rate=18, taxable_amount=1000, gst_amount=180, total_amount=1180, cgst_amount=90, sgst_amount=90, hsn_code=None)])
    # an accounting-only bill: figures, no item lines
    SaleInvoice.objects.bulk_create([SaleInvoice(
        outlet=outlet, invoice_no='M-2', invoice_date=noon, billed_by=staff, sale_type='RETAIL', billing_basis='MRP',
        subtotal=100, taxable_amount=100, cgst_amount=9, sgst_amount=9, grand_total=118, payment_mode='cash',
        cash_paid=118, amount_paid=118)])
    # returned goods, no original bill, header = whatever refund ledger was found (here: none)
    back, = SalesReturn.objects.bulk_create([SalesReturn(
        outlet=outlet, return_no='M-SR', return_date=day, reason='Marg sale return', total_amount=0, refund_mode='cash',
        original_sale=None, manual_override=True, created_by=staff)])
    SalesReturnItem.objects.bulk_create([SalesReturnItem(
        sales_return=back, batch=batch, product_name=product.name, batch_no='M', qty_returned=1, qty_returned_strips=1,
        return_rate=118, total_amount=118)])

    bought, = PurchaseInvoice.objects.bulk_create([PurchaseInvoice(
        outlet=outlet, distributor=supplier, invoice_no='M-P', invoice_date=day, status='POSTED', subtotal=2000,
        taxable_amount=2000, gst_amount=360, grand_total=2360, amount_paid=2360, outstanding=0, created_by=staff)])
    PurchaseItem.objects.bulk_create([PurchaseItem(
        invoice=bought, batch=batch, master_product=product, batch_no='M', expiry_date=datetime.date(2028, 1, 1), pkg=1,
        qty=20, actual_qty=20, purchase_rate=100, gst_rate=18, mrp=200, ptr=100, pts=100, taxable_amount=2000,
        gst_amount=360, total_amount=2360)])
    if igst_booked:
        ledger = Ledger.objects.create(outlet=outlet, name='IGST PURCHASE 18%', group=group)
        entry = JournalEntry.objects.create(outlet=outlet, source_type='PURCHASE', source_id=bought.id, date=day)
        JournalLine.objects.create(journal_entry=entry, ledger=ledger, debit_amount=360, credit_amount=0)
    # a purchase return: tax on the header only, no rate on the line
    note, = DebitNote.objects.bulk_create([DebitNote(
        outlet=outlet, debit_note_no='M-DN', date=day, distributor=supplier, reason='Marg purchase return', subtotal=100,
        gst_amount=18, total_amount=118, status='adjusted', created_by=staff)])
    DebitNoteItem.objects.bulk_create([DebitNoteItem(debit_note=note, batch=batch, product_name=product.name, qty=1, rate=100,
                                                     total=100)])
    return bought


@pytest.mark.django_db
def test_imported_books_are_counted_in_full():
    outlet, staff, batch, client, _ = world()
    imported_books(outlet, staff, batch)
    data = summary(client)['gstr3b']
    outward = data['sup_details']['osup_det']
    # sales 1000 + the line-less 100, less the returned 100
    assert outward['txval'] == pytest.approx(1000.0)
    assert outward['camt'] + outward['samt'] == pytest.approx(180.0)
    # credit: 360 bought less 18 returned
    assert data['net_itc'] == {'igst': 0, 'cgst': 171.0, 'sgst': 171.0, 'total': 342.0}


@pytest.mark.django_db
def test_an_imported_purchase_booked_to_igst_stays_igst():
    outlet, staff, batch, client, _ = world()
    # no GSTIN, so the books decide the tax type; and no GSTIN, so none of it is claimed
    imported_books(outlet, staff, batch, igst_booked=True, supplier_gstin='')
    data = summary(client)['gstr3b']
    row = GSTTransactionSnapshot.objects.get(outlet=outlet, transaction_type='purchase').snapshot_json
    assert row['is_interstate'] is True
    assert sum(D(str(v['igst'])) for v in row['items_by_rate'].values()) == D('360')
    assert data['net_itc']['total'] == 0


# ── a supplier without a GSTIN gives no input credit ─────────────────────────

def credit_warnings(data):
    return [w['message'] for w in data['validation']['warnings'] if w['code'] == 'GST-ITC-NO-GSTIN']


def bought_without_gstin(outlet, staff, batch):
    """A purchase of 180 GST and a return of 18 of it, from a supplier with no GSTIN."""
    from apps.accounts.services import DebitNoteService
    invoice = purchase(outlet, staff, batch.product, gstin='', number='P-URD')
    item = invoice.items.get()
    DebitNoteService.create(
        str(outlet.id), str(staff.id),
        {'distributor_id': str(invoice.distributor_id), 'purchase_invoice_id': str(invoice.id), 'date': datetime.date(2026, 8, 12),
         'reason': 'damaged', 'subtotal': 100, 'gst_amount': 18, 'total_amount': 118,
         'items': [{'batch_id': str(item.batch_id), 'product_name': 'x', 'qty': 1, 'rate': 100, 'gst_rate': 18, 'total': 118}]})
    return invoice


@pytest.mark.django_db
def test_a_supplier_without_a_gstin_gives_no_credit_and_the_screen_says_so():
    outlet, staff, batch, client, _ = world()
    bought_without_gstin(outlet, staff, batch)
    purchase(outlet, staff, batch.product, number='P-REG')                    # a registered supplier is counted
    data = summary(client)
    assert data['gstr3b']['net_itc'] == {'igst': 0, 'cgst': 90.0, 'sgst': 90.0, 'total': 180.0}     # not 180 + 162
    [message] = credit_warnings(data)
    assert '162.00' in message and '2 purchase document(s)' in message and 'Supplier P-URD' in message
    assert data['validation']['is_valid_for_export'] is True                  # it informs, it does not block
    assert not credit_warnings(summary(client, return_type='gstr1', **AUGUST))
    book = openpyxl.load_workbook(io.BytesIO(client.get(reverse('gst-export-gstr3b-excel', args=['082026'])).content),
                                  data_only=False)
    assert book is not None


@pytest.mark.django_db
@pytest.mark.parametrize('where', ['supplier', 'ledger'])
def test_entering_the_gstin_brings_the_credit_back_without_a_rebuild(where):
    outlet, staff, batch, client, _ = world()
    invoice = bought_without_gstin(outlet, staff, batch)
    assert summary(client)['gstr3b']['net_itc']['total'] == 0
    rows = set(GSTTransactionSnapshot.objects.filter(outlet=outlet).values_list('id', 'updated_at'))
    if where == 'supplier':
        url = reverse('distributor-detail', args=[invoice.distributor_id])
    else:
        url = reverse('ledger-detail', args=[Ledger.objects.get(linked_distributor_id=invoice.distributor_id).id])
    r = client.put(f'{url}?outletId={outlet.id}', {'gstin': '27PQRST5678G1Z2', 'outletId': str(outlet.id)}, format='json')
    assert r.status_code == 200, r.content
    data = summary(client)
    assert data['gstr3b']['net_itc']['total'] == 162.0 and not credit_warnings(data)
    assert set(GSTTransactionSnapshot.objects.filter(outlet=outlet).values_list('id', 'updated_at')) == rows


@pytest.mark.django_db
def test_a_row_whose_purchase_is_gone_is_judged_on_what_it_recorded():
    import uuid
    outlet, *_ = world()
    from apps.reports.gstr_builders import GSTR3BBuilder
    tax = {'items_by_rate': {'18.00': {'taxable_amount': 100, 'igst': 0, 'cgst': 9, 'sgst': 9, 'cess': 0}}}
    for number, recorded in (('GONE-REG', {'distributor_gstin': '27PQRST5678G1Z2'}), ('GONE-URD', {'distributor_gstin': ''}),
                             ('GONE-RCM', {'distributor_gstin': '', 'is_rcm': True})):
        GSTTransactionSnapshot.objects.create(
            outlet=outlet, gstin=outlet.gstin, period='082026', transaction_type='purchase', document_id=uuid.uuid4(),
            document_number=number, document_date=datetime.date(2026, 8, 3), snapshot_json={**tax, **recorded})
    builder = GSTR3BBuilder(outlet.gstin, '082026')
    claimed = {row['ty']: row['camt'] for row in builder.generate_json()['itc_elg']['itc_avl']}
    assert claimed == {'Inward supplies liable to reverse charge': D('9.00'), 'All other ITC': D('9.00')}
    assert builder.itc_left_out['documents'] == 1


@pytest.mark.django_db
def test_a_large_month_is_built_in_chunks(monkeypatch):
    import apps.reports.gst_snapshot_service as service
    monkeypatch.setattr(service, 'BUILD_CHUNK', 2)
    outlet, staff, batch, client, buyer = world(customer_state='Maharashtra')
    for n in range(5):
        sell(outlet, staff, batch, client, buyer, packs=1)
    assert service.ensure_gst_snapshots(outlet) == []
    assert GSTTransactionSnapshot.objects.filter(outlet=outlet, transaction_type='sale').count() == 5


# ── changes after the report has been read ───────────────────────────────────

@pytest.mark.django_db
def test_editing_a_purchase_and_a_debit_note_changes_the_credit():
    from apps.accounts.debit_note_update_service import atomic_debit_note_update
    from apps.accounts.services import DebitNoteService
    from apps.purchases.services import atomic_purchase_update

    outlet, staff, batch, client, _ = world()
    invoice = purchase(outlet, staff, batch.product, number='P-E')
    item = invoice.items.get()
    note = DebitNoteService.create(
        str(outlet.id), str(staff.id),
        {'distributor_id': str(invoice.distributor_id), 'purchase_invoice_id': str(invoice.id), 'date': datetime.date(2026, 8, 12),
         'reason': 'damaged', 'subtotal': 100, 'gst_amount': 18, 'total_amount': 118,
         'items': [{'batch_id': str(item.batch_id), 'product_name': 'x', 'qty': 1, 'rate': 100, 'gst_rate': 18, 'total': 118}]})
    assert summary(client)['gstr3b']['net_itc']['total'] == pytest.approx(162.0)

    atomic_debit_note_update(
        str(note.id), str(outlet.id), {'revisionReasonCode': 'CORRECTION', 'revisionReasonText': 'two packs went back', 'reason': 'damaged',
                       'date': '2026-08-12', 'items': [{'batch_id': str(item.batch_id), 'product_name': 'x', 'qty': 2, 'gst_rate': 18}]},
        str(staff.id))
    assert summary(client)['gstr3b']['net_itc']['total'] == pytest.approx(144.0)

    ledger = Ledger.objects.get(linked_distributor=invoice.distributor)
    atomic_purchase_update(
        invoice.id,
        {'outletId': str(outlet.id), 'partyLedgerId': str(ledger.id), 'invoiceNo': 'P-E', 'invoiceDate': '2026-08-10T00:00:00Z',
         'purchaseType': 'credit', 'subtotal': 500, 'discountAmount': 0, 'taxableAmount': 500, 'gstAmount': 90, 'cessAmount': 0,
         'grandTotal': 590, 'revisionReasonCode': 'CORRECTION', 'revisionReasonText': 'half the quantity arrived',
         'items': [{'masterProductId': str(batch.product_id), 'batchNo': item.batch_no, 'expiryDate': '2028-12-31T00:00:00Z',
                    'qty': 5, 'actualQty': 5, 'pkg': 1, 'purchaseRate': 100, 'mrp': 200, 'saleRate': 180, 'ptr': 100, 'pts': 95,
                    'gstRate': 18, 'taxableAmount': 500, 'gstAmount': 90, 'totalAmount': 590}]},
        str(outlet.id), str(staff.id))
    assert summary(client)['gstr3b']['net_itc']['total'] == pytest.approx(90.0 - 36.0)


@pytest.mark.django_db
def test_a_cancelled_bill_cannot_be_returned():
    outlet, staff, batch, client, buyer = world(customer_state='Maharashtra')
    invoice = sell(outlet, staff, batch, client, buyer)
    SaleInvoice.objects.filter(pk=invoice.pk).update(is_cancelled=True)
    assert give_back(client, outlet, invoice, 1, '100').status_code == 400


@pytest.mark.django_db
def test_reconciliation_screens_survive_a_purchase_changed_after_the_run():
    from apps.gst.services.reconciliation import run_advisory_reconciliation
    from apps.reports.models import GSTR2BData, GSTR2BImportJob, ITCReconciliationResult
    outlet, staff, batch, client, _ = world()
    invoice = purchase(outlet, staff, batch.product, number='P-R')
    job = GSTR2BImportJob.objects.create(outlet=outlet, gstin=outlet.gstin, period='082026', status='COMPLETED')
    GSTR2BData.objects.create(outlet=outlet, import_job=job, period='082026', supplier_gstin='27PQRST5678G1Z2',
                              invoice_number='P-R', invoice_date=datetime.date(2026, 8, 10), taxable_value=D('1000'),
                              cgst=D('90'), sgst=D('90'), document_type='B2B')
    run_advisory_reconciliation('082026', str(outlet.id), outlet.gstin)

    invoice.save()          # the purchase changed: its GST row is dropped, so the old run no longer points at it
    assert ITCReconciliationResult.objects.get().purchase_snapshot is None
    for url in ('/api/v1/gst/periods/082026/gstr2b-reconciliation/', '/api/v1/gst/reconciliation/082026/',
                reverse('gst-export-reconciliation-excel', args=['082026']), reverse('gst-export-gstr2b-json', args=['082026']),
                reverse('gst-export', args=['082026', 'reconciliation'])):
        r = client.get(url)
        assert r.status_code == 200, (url, r.content[:400])
    # running it again links it up
    run = run_advisory_reconciliation('082026', str(outlet.id), outlet.gstin)
    assert ITCReconciliationResult.objects.get(run=run).purchase_snapshot is not None


@pytest.mark.django_db
def test_for_a_supplier_the_ledger_state_leads_when_there_is_no_gstin():
    outlet, *_ = world()
    group, _ = LedgerGroup.objects.get_or_create(outlet=outlet, name='Sundry Creditors', defaults={'nature': 'liability'})
    supplier = Distributor.objects.create(outlet=outlet, name='Moved', state='Maharashtra')
    ledger = Ledger.objects.create(outlet=outlet, name='Moved Ledger', group=group, state='Gujarat', linked_distributor=supplier)
    assert decide_supply(outlet, supplier).interstate is True
    assert decide_supply(outlet, supplier, ledger).interstate is True


@pytest.mark.django_db
def test_a_document_that_cannot_be_included_is_shown_and_blocks_the_downloads(monkeypatch):
    import apps.reports.gst_snapshot_service as service
    outlet, staff, batch, client, buyer = world(customer_state='Maharashtra')
    invoice = sell(outlet, staff, batch, client, buyer)

    def broken(document):
        raise ValueError('boom')

    monkeypatch.setattr(service, 'create_sale_snapshots', broken)
    validation = summary(client)['validation']
    assert validation['is_valid_for_export'] is False
    assert any(invoice.invoice_no in e['message'] for e in validation['blocking_errors'])
    for url in (reverse('gst-export', args=['082026', 'gstr1_json']), reverse('gst-export-gstr1-excel', args=['082026']),
                reverse('gst-export-gstr3b-excel', args=['082026']), reverse('gst-export-ca-working-paper', args=['082026'])):
        r = client.get(url)
        assert r.status_code == 422 and invoice.invoice_no in r.content.decode(), (url, r.status_code)


@pytest.mark.django_db
def test_einvoice_and_ewaybill_name_the_buyers_own_state():
    from apps.integrations.sandbox.einvoice import generate_irn_payload
    from apps.integrations.sandbox.ewaybill import generate_ewb_payload
    # a customer saved from the screen: GSTIN of Gujarat, state_code left at its default of 27
    outlet, staff, batch, client, buyer = world(customer_state='Gujarat', gstin='24ABCDE1234F1Z5', state_code='27')
    invoice = sell(outlet, staff, batch, client, buyer)
    irn = generate_irn_payload(invoice)
    assert irn['BuyerDtls']['Stcd'] == '24' and irn['BuyerDtls']['Pos'] == '24'
    assert irn['ItemList'][0]['HsnCd'] == '2202'
    ewb = generate_ewb_payload(invoice)
    assert ewb['toStateCode'] == 24 and ewb['actualToStateCode'] == 24
