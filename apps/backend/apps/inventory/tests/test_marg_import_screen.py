"""
Settings -> Import from Marg (apps/inventory/marg_import_views.py + marg_import/run.py).

The promises: only a super admin can use it; a wrong file is refused in plain words; "Check" changes nothing; "Import"
needs the outlet's name and the user's own password and then loads everything in one go; an outlet that works in MediFlow
(or holds data the importer did not write) is locked; files of another Marg company are refused; the shop's answers are
used and remembered.
"""
import io
from datetime import date
from decimal import Decimal as D

import pytest
from django.core.management import call_command
from openpyxl import load_workbook
from rest_framework.test import APIClient

from apps.accounts.models import Customer, Ledger
from apps.accounts.tests.factories import OutletFactory, StaffFactory
from apps.billing.models import SaleInvoice
from apps.inventory.marg_import import files, report
from apps.inventory.models import Batch, MargImportRun

PASSWORD = 'Secret#123'


def master_xml(company='TEST PHARMA'):
    return f"""<ENVELOPE><HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER><BODY><IMPORTDATA><REQUESTDESC>
<STATICVARIABLES><SVCURRENTCOMPANY>{company} (From 01-04-2026)</SVCURRENTCOMPANY></STATICVARIABLES></REQUESTDESC><REQUESTDATA>
<TALLYMESSAGE><GROUP NAME="CURRENT ASSETS" RESERVEDNAME=""><PARENT/></GROUP></TALLYMESSAGE>
<TALLYMESSAGE><GROUP NAME="SUNDRY DEBTORS" RESERVEDNAME=""><PARENT>CURRENT ASSETS</PARENT></GROUP></TALLYMESSAGE>
<TALLYMESSAGE><GROUP NAME="CASH-IN-HAND" RESERVEDNAME=""><PARENT>CURRENT ASSETS</PARENT></GROUP></TALLYMESSAGE>
<TALLYMESSAGE><GROUP NAME="CURRENT LIABILITIES" RESERVEDNAME=""><PARENT/></GROUP></TALLYMESSAGE>
<TALLYMESSAGE><GROUP NAME="DUTIES &amp; TAXES" RESERVEDNAME=""><PARENT>CURRENT LIABILITIES</PARENT></GROUP></TALLYMESSAGE>
<TALLYMESSAGE><GROUP NAME="TAX - SGST" RESERVEDNAME=""><PARENT>DUTIES  TAXES</PARENT></GROUP></TALLYMESSAGE>
<TALLYMESSAGE><GROUP NAME="SALES LOCAL" RESERVEDNAME=""><PARENT>Sales Accounts</PARENT></GROUP></TALLYMESSAGE>
<TALLYMESSAGE><LEDGER NAME="CASH" RESERVEDNAME=""><PARENT>CASH-IN-HAND</PARENT><OPENINGBALANCE>-1000.00</OPENINGBALANCE></LEDGER></TALLYMESSAGE>
<TALLYMESSAGE><LEDGER NAME="DR SHAH" RESERVEDNAME=""><PARENT>SUNDRY DEBTORS</PARENT><OPENINGBALANCE>-500.00</OPENINGBALANCE></LEDGER></TALLYMESSAGE>
<TALLYMESSAGE><LEDGER NAME="SGST SALES TAX 2.5 %" RESERVEDNAME=""><PARENT>TAX - SGST</PARENT><OPENINGBALANCE>0</OPENINGBALANCE></LEDGER></TALLYMESSAGE>
<TALLYMESSAGE><LEDGER NAME="CGST SALES TAX 2.5 %" RESERVEDNAME=""><PARENT>TAX - SGST</PARENT><OPENINGBALANCE>0</OPENINGBALANCE></LEDGER></TALLYMESSAGE>
<TALLYMESSAGE><LEDGER NAME="GST LOCAL SALES 5 %" RESERVEDNAME=""><PARENT>SALES LOCAL</PARENT><OPENINGBALANCE>0</OPENINGBALANCE></LEDGER></TALLYMESSAGE>
<TALLYMESSAGE><STOCKITEM NAME="KNEE CAP L" RESERVEDNAME=""><PARENT>ACME</PARENT><BASEUNITS>TAB</BASEUNITS><OPENINGBALANCE>4 TAB</OPENINGBALANCE>
<OPENINGVALUE>400.00</OPENINGVALUE><OPENINGRATE>100.00</OPENINGRATE><LANGUAGENAME.LIST><GSTDETAILS.LIST><HSNCODE>9021</HSNCODE><STATEWISEDETAILS.LIST>
<RATEDETAILS.LIST><GSTRATEDUTYHEAD>Integrated Tax</GSTRATEDUTYHEAD><GSTRATE> 5.00</GSTRATE></RATEDETAILS.LIST></STATEWISEDETAILS.LIST></GSTDETAILS.LIST></LANGUAGENAME.LIST></STOCKITEM></TALLYMESSAGE>
<TALLYMESSAGE><STOCKITEM NAME="WALKER BOOT" RESERVEDNAME=""><PARENT>ACME</PARENT><BASEUNITS>TAB</BASEUNITS><LANGUAGENAME.LIST><GSTDETAILS.LIST><HSNCODE>9021</HSNCODE>
<STATEWISEDETAILS.LIST><RATEDETAILS.LIST><GSTRATEDUTYHEAD>Integrated Tax</GSTRATEDUTYHEAD><GSTRATE> 5.00</GSTRATE></RATEDETAILS.LIST></STATEWISEDETAILS.LIST></GSTDETAILS.LIST></LANGUAGENAME.LIST></STOCKITEM></TALLYMESSAGE>
</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>"""


def daybook_xml(company='TEST PHARMA'):
    return f"""<ENVELOPE><BODY><IMPORTDATA><REQUESTDESC><STATICVARIABLES><SVCURRENTCOMPANY>{company}</SVCURRENTCOMPANY></STATICVARIABLES></REQUESTDESC><REQUESTDATA>
<TALLYMESSAGE><VOUCHER VCHTYPE="Sales" ACTION="Alter"><DATE>20260601</DATE><NARRATION>R1 9876500041RAVI KUMAR</NARRATION><VOUCHERNUMBER>R1</VOUCHERNUMBER>
<PARTYLEDGERNAME>CASH</PARTYLEDGERNAME>
<LEDGERENTRIES.LIST><LEDGERNAME>CASH</LEDGERNAME><AMOUNT>-1050.00</AMOUNT></LEDGERENTRIES.LIST>
<LEDGERENTRIES.LIST><LEDGERNAME>SGST SALES TAX 2.5 %</LEDGERNAME><AMOUNT>25.00</AMOUNT></LEDGERENTRIES.LIST>
<LEDGERENTRIES.LIST><LEDGERNAME>CGST SALES TAX 2.5 %</LEDGERNAME><AMOUNT>25.00</AMOUNT></LEDGERENTRIES.LIST>
<ALLINVENTORYENTRIES.LIST><STOCKITEMNAME>KNEE CAP L</STOCKITEMNAME><RATE>1050.00/TAB.</RATE><ACTUALQTY>1.000 TAB</ACTUALQTY><BILLEDQTY>1.000 TAB</BILLEDQTY>
<AMOUNT>1000.00</AMOUNT><ACCOUNTINGALLOCATIONS.LIST><TAXCLASSIFICATIONNAME>LS-GST 5 %</TAXCLASSIFICATIONNAME><LEDGERNAME>GST LOCAL SALES 5 %</LEDGERNAME><AMOUNT>1000.00</AMOUNT></ACCOUNTINGALLOCATIONS.LIST>
</ALLINVENTORYENTRIES.LIST></VOUCHER></TALLYMESSAGE>
</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>"""


HEAD = ['Code', 'Product Name', 'Unit', 'Current Stock', 'Sales Scheme', '', 'Purc.Scheme', '', 'Cost Price', 'Value', 'M.R.P.',
        'Purchase Price', 'Sales Price', 'Company', 'Manufacturer', 'Rec.Date', 'Batch', 'MFG', 'EXP', 'Supplier', 'Inv.No',
        'Inv.Date', 'Rack No.', 'Barcode']


def stock_sheet(company='TEST PHARMA', walker_mrp=0.0):
    def line(name, stock, cost, mrp, batch=''):
        r = [''] * 24
        r[0], r[1], r[2], r[3], r[8], r[9], r[10], r[11], r[13], r[16], r[18] = 'C', name, 'TAB.', float(stock), float(cost), float(stock) * float(cost), float(mrp), float(cost), 'ACME', batch, '  -   -'
        return r
    rows = [[company + ' ' * 50 + 'ADDRESS'] + [''] * 23, ['STOCK REPORT AS ON DATE 24-11-2026'] + [''] * 23, HEAD, [''] * 24,
            line('KNEE CAP L', 5, 100, 310, 'XL'), line('WALKER BOOT', 1, 2500, walker_mrp)]
    return files.parse_stock_rows(rows)


@pytest.fixture
def shop(monkeypatch):
    outlet = OutletFactory(name='Test Pharma Outlet')
    call_command('seed_ledgers', outlet_id=str(outlet.id))
    boss = StaffFactory(outlet=outlet, role='super_admin')
    boss.set_password(PASSWORD)
    boss.save()
    client = APIClient()
    client.force_authenticate(user=boss)
    sheets = {'TEST PHARMA': stock_sheet()}
    # the .xls itself needs Marg; the reader is tested on its own (test_marg_import.py). Here the bytes name the sheet to use.
    monkeypatch.setattr(files, 'stock_from_bytes', lambda data: sheets[data.decode()])
    return outlet, boss, client, sheets


def upload(client, outlet, company='TEST PHARMA', master=None, daybook=None, stock=None):
    data = {
        'master': io.BytesIO((master if master is not None else master_xml(company)).encode('latin-1')),
        'daybook': io.BytesIO((daybook if daybook is not None else daybook_xml(company)).encode('latin-1')),
        'stock': io.BytesIO((stock if stock is not None else company).encode()),
    }
    for k, v in data.items():
        v.name = f'{k}.xml'
    return client.post(f'/api/v1/inventory/marg-import/?outletId={outlet.id}', data, format='multipart')


def apply(client, run_id, outlet, password=PASSWORD, accept=True, confirm=None):
    return client.post(f'/api/v1/inventory/marg-import/{run_id}/apply/', {'confirm': outlet.name if confirm is None else confirm,
                                                                        'password': password, 'acceptOpenIssues': accept}, format='json')


@pytest.mark.django_db
def test_only_a_super_admin_can_open_it(shop):
    outlet, boss, client, _ = shop
    admin = StaffFactory(outlet=outlet, role='admin')
    other = APIClient()
    other.force_authenticate(user=admin)
    assert other.get(f'/api/v1/inventory/marg-import/?outletId={outlet.id}').status_code == 403
    assert client.get(f'/api/v1/inventory/marg-import/?outletId={outlet.id}').status_code == 200


@pytest.mark.django_db
def test_a_wrong_file_is_refused_in_plain_words(shop):
    outlet, boss, client, sheets = shop
    r = upload(client, outlet, master=daybook_xml(), daybook=master_xml())
    assert r.status_code == 400 and 'swap' in r.json()['error']['message']
    r = upload(client, outlet, daybook=daybook_xml('OTHER SHOP'))
    assert r.status_code == 400 and 'same Marg company' in r.json()['error']['message']
    sheets['OTHER SHOP'] = stock_sheet('OTHER SHOP')
    r = upload(client, outlet, stock='OTHER SHOP')
    assert r.status_code == 400 and 'stock report is from "OTHER SHOP"' in r.json()['error']['message']
    r = client.post(f'/api/v1/inventory/marg-import/?outletId={outlet.id}', {}, format='multipart')
    assert r.json()['error']['code'] == 'FILE_MISSING'
    assert not MargImportRun.objects.exists()


@pytest.mark.django_db
def test_check_shows_a_preview_and_changes_nothing(shop):
    outlet, boss, client, _ = shop
    r = upload(client, outlet)
    assert r.status_code == 202
    run = r.json()
    assert run['status'] == 'checked', run['error']
    p = run['preview']
    assert p['company'] == 'TEST PHARMA' and p['stockDate'] == '2026-11-24' and p['locked'] == ''
    assert (p['now']['batches'], p['marg']['batches']) == (0, 2)
    assert (p['now']['saleBills'], p['marg']['saleBills'], p['marg']['salesTotal']) == (0, 1, 1050.0)
    assert p['marg']['openingStock'] == 400.0 and p['marg']['customers'] == 2         # DR SHAH + the mobile on the bill
    assert p['problems']['issues']['mrp_missing']['count'] == 1 and p['problems']['issues']['mrp_missing']['blocksBilling']
    assert 'plGrossProfit' in p['marg']
    # nothing was saved
    assert not Batch.objects.filter(outlet=outlet).exists() and not SaleInvoice.objects.filter(outlet=outlet).exists()
    assert not Customer.objects.filter(outlet=outlet).exists()
    # the forms can be downloaded
    f = client.get(f'/api/v1/inventory/marg-import/{run["id"]}/files/shop/')
    assert f.status_code == 200 and 'please-fill-shop' in f['Content-Disposition']
    assert load_workbook(io.BytesIO(f.content)).sheetnames == [report.SHEET_ONE]
    assert client.get(f'/api/v1/inventory/marg-import/{run["id"]}/files/accountant/').status_code == 200
    assert client.get(f'/api/v1/inventory/marg-import/{run["id"]}/files/nothing/').status_code == 404


@pytest.mark.django_db
def test_import_needs_the_name_the_password_and_the_open_issues_ticked(shop):
    outlet, boss, client, _ = shop
    run = upload(client, outlet).json()
    assert apply(client, run['id'], outlet, confirm='test pharma outlet').json()['error']['code'] == 'CONFIRM_NAME'
    assert apply(client, run['id'], outlet, accept=False).json()['error']['code'] == 'OPEN_ISSUES'
    assert apply(client, run['id'], outlet, password='nope').json()['error']['code'] == 'WRONG_PASSWORD'
    assert not Batch.objects.filter(outlet=outlet).exists()
    r = apply(client, run['id'], outlet)
    assert r.status_code == 202 and r.json()['status'] == 'done', r.json()['error']
    assert Batch.objects.filter(outlet=outlet, is_active=True).count() == 2
    sale = SaleInvoice.objects.get(outlet=outlet, invoice_no='R1')
    assert sale.grand_total == D('1050') and sale.customer.phone == '9876500041'
    assert Ledger.objects.get(outlet=outlet, name='DR SHAH').group.name == 'Sundry Debtors'
    from apps.audit.models import ActivityEvent
    assert ActivityEvent.objects.filter(code='data.imported', entity_id=str(run['id'])).exists()


@pytest.mark.django_db
def test_an_outlet_working_in_mediflow_is_locked(shop):
    outlet, boss, client, _ = shop
    run = upload(client, outlet).json()
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    # importing again is fine while nothing was made in MediFlow
    again = upload(client, outlet).json()
    assert again['status'] == 'checked' and again['preview']['locked'] == ''
    # a bill made at the counter after the import locks it: not even a check runs (it would reload the books)
    from apps.billing.tests.factories import make_test_invoice
    make_test_invoice(outlet, boss, paid=10)
    state = client.get(f'/api/v1/inventory/marg-import/?outletId={outlet.id}').json()
    assert 'started working in MediFlow' in state['locked']
    runs = MargImportRun.objects.count()
    r = upload(client, outlet)
    assert r.status_code == 409 and r.json()['error']['code'] == 'LOCKED' and MargImportRun.objects.count() == runs
    r = apply(client, again['id'], outlet)
    assert r.status_code == 409 and r.json()['error']['code'] == 'LOCKED'


@pytest.mark.django_db
def test_an_outlet_with_data_the_importer_did_not_write_is_locked(shop):
    outlet, boss, client, _ = shop
    Customer.objects.create(outlet=outlet, name='WALK IN', phone='9876500042')
    r = upload(client, outlet)
    assert r.status_code == 409 and 'did not load (1 customers)' in r.json()['error']['message']
    assert not MargImportRun.objects.exists()
    assert Customer.objects.filter(outlet=outlet, name='WALK IN').exists()


@pytest.mark.django_db
def test_a_run_is_started_once(shop):
    outlet, boss, client, _ = shop
    from apps.inventory.marg_import import run as R
    run = upload(client, outlet).json()
    R.run_job(run['id'], True, boss.id)                 # a second delivery of a task, or a task for a run not queued
    assert MargImportRun.objects.get(id=run['id']).status == 'checked'
    assert not Batch.objects.filter(outlet=outlet).exists()
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    r = apply(client, run['id'], outlet)                # pressed twice
    assert r.status_code == 409 and r.json()['error']['code'] == 'NOT_CHECKED'


@pytest.mark.django_db
def test_a_run_stuck_after_a_server_restart_is_failed(shop):
    outlet, boss, client, _ = shop
    from datetime import timedelta
    from django.utils import timezone
    run = upload(client, outlet).json()
    MargImportRun.objects.filter(id=run['id']).update(status='importing', status_at=timezone.now() - timedelta(minutes=30))
    r = client.get(f'/api/v1/inventory/marg-import/{run["id"]}/').json()
    assert r['status'] == 'failed' and 'Nothing was saved' in r['error']
    assert client.get(f'/api/v1/inventory/marg-import/?outletId={outlet.id}').json()['busy'] is False


@pytest.mark.django_db
def test_files_of_another_marg_company_are_refused_once_linked(shop):
    outlet, boss, client, sheets = shop
    run = upload(client, outlet).json()
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    sheets['OTHER SHOP'] = stock_sheet('OTHER SHOP')
    r = upload(client, outlet, company='OTHER SHOP')
    assert r.status_code == 400 and 'linked to the Marg company "TEST PHARMA"' in r.json()['error']['message']


@pytest.mark.django_db
def test_the_shops_answers_are_used_and_remembered(shop):
    outlet, boss, client, _ = shop
    run = upload(client, outlet).json()
    wb = load_workbook(io.BytesIO(client.get(f'/api/v1/inventory/marg-import/{run["id"]}/files/shop/').content))
    ws = wb[report.SHEET_ONE]
    row = next(i for i, r in enumerate(ws.iter_rows(values_only=True), start=1) if r[1] == 'WALKER BOOT' and r[6] == 'MRP')
    ws.cell(row=row, column=6, value=4500)
    buf = io.BytesIO()
    wb.save(buf)
    empty = io.BytesIO(client.get(f'/api/v1/inventory/marg-import/{run["id"]}/files/shop/').content)
    empty.name = 'form.xlsx'
    assert client.post(f'/api/v1/inventory/marg-import/{run["id"]}/answers/', {'file': empty}, format='multipart').json()['error']['code'] == 'EMPTY_FORM'
    filled = io.BytesIO(buf.getvalue())
    filled.name = 'form.xlsx'
    r = client.post(f'/api/v1/inventory/marg-import/{run["id"]}/answers/', {'file': filled}, format='multipart').json()
    assert r['status'] == 'checked' and r['hasAnswers'] and 'mrp_missing' not in r['preview']['problems']['issues']
    assert apply(client, run['id'], outlet, accept=False).json()['status'] == 'done'      # nothing blocks billing now
    assert Batch.objects.get(outlet=outlet, product__name='WALKER BOOT').mrp == D('4500')
    # the next import of this outlet starts with the same answers
    nxt = upload(client, outlet).json()
    assert nxt['hasAnswers'] and 'mrp_missing' not in nxt['preview']['problems']['issues']


@pytest.mark.django_db
def test_another_outlet_cannot_be_imported_into(shop):
    outlet, boss, client, _ = shop
    foreign = OutletFactory(name='Elsewhere')        # another organization
    assert client.get(f'/api/v1/inventory/marg-import/?outletId={foreign.id}').status_code == 404
    assert upload(client, foreign).status_code == 404


@pytest.mark.django_db
def test_a_new_outlet_without_staff_gets_the_importer_on_its_old_bills(shop):
    outlet, boss, client, _ = shop
    fresh = OutletFactory(name='Fresh Branch', organization=outlet.organization)
    call_command('seed_ledgers', outlet_id=str(fresh.id))
    run = upload(client, fresh).json()
    assert run['status'] == 'checked', run['error']
    assert apply(client, run['id'], fresh).json()['status'] == 'done'
    assert SaleInvoice.objects.get(outlet=fresh, invoice_no='R1').billed_by == boss
