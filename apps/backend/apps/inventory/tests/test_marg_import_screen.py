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


def master_xml(company='TEST PHARMA', extra=''):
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
<STATEWISEDETAILS.LIST><RATEDETAILS.LIST><GSTRATEDUTYHEAD>Integrated Tax</GSTRATEDUTYHEAD><GSTRATE> 5.00</GSTRATE></RATEDETAILS.LIST></STATEWISEDETAILS.LIST></GSTDETAILS.LIST></LANGUAGENAME.LIST></STOCKITEM></TALLYMESSAGE>{extra}
</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>"""


def daybook_xml(company='TEST PHARMA', bill='R1', day='20260601'):
    return f"""<ENVELOPE><BODY><IMPORTDATA><REQUESTDESC><STATICVARIABLES><SVCURRENTCOMPANY>{company}</SVCURRENTCOMPANY></STATICVARIABLES></REQUESTDESC><REQUESTDATA>
<TALLYMESSAGE><VOUCHER VCHTYPE="Sales" ACTION="Alter"><DATE>{day}</DATE><NARRATION>{bill} 9876500041RAVI KUMAR</NARRATION><VOUCHERNUMBER>{bill}</VOUCHERNUMBER>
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


def stock_sheet(company='TEST PHARMA', walker_mrp=0.0, extra=(), supplier=''):
    def line(name, stock, cost, mrp, batch=''):
        r = [''] * 24
        r[19] = supplier
        r[0], r[1], r[2], r[3], r[8], r[9], r[10], r[11], r[13], r[16], r[18] = 'C', name, 'TAB.', float(stock), float(cost), float(stock) * float(cost), float(mrp), float(cost), 'ACME', batch, '  -   -'
        return r
    rows = [[company + ' ' * 50 + 'ADDRESS'] + [''] * 23, ['STOCK REPORT AS ON DATE 24-11-2026'] + [''] * 23, HEAD, [''] * 24,
            line('KNEE CAP L', 5, 100, 310, 'XL'), line('WALKER BOOT', 1, 2500, walker_mrp)] + [line(*e) for e in extra]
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


def upload(client, outlet, company='TEST PHARMA', master=None, daybook=None, stock=None, only=('master', 'daybook', 'stock')):
    data = {
        'master': io.BytesIO((master if master is not None else master_xml(company)).encode('latin-1')),
        'daybook': io.BytesIO((daybook if daybook is not None else daybook_xml(company)).encode('latin-1')),
        'stock': io.BytesIO((stock if stock is not None else company).encode()),
    }
    data = {k: v for k, v in data.items() if k in only}
    for k, v in data.items():
        v.name = f'{k}.xml'
    return client.post(f'/api/v1/inventory/marg-import/?outletId={outlet.id}', data, format='multipart')


def apply(client, run_id, outlet, password=PASSWORD, accept=True, confirm=None, shorter=False):
    return client.post(f'/api/v1/inventory/marg-import/{run_id}/apply/', {'confirm': outlet.name if confirm is None else confirm,
                                                                        'password': password, 'acceptOpenIssues': accept,
                                                                        'acceptShorterBooks': shorter}, format='json')


def choose(client, run_id, **body):
    return client.post(f'/api/v1/inventory/marg-import/{run_id}/choices/', body, format='json')


def catalogue(name, **kw):
    from apps.inventory.models import MasterProduct
    base = dict(name=name, composition='.', manufacturer='OTHER CO', category='X', drug_type='surgical', schedule_type='OTC',
                hsn_code='9022', gst_rate=D('12'), pack_size=1, pack_unit='piece', pack_type='box', mrp=D('0'))
    base.update(kw)
    return MasterProduct.objects.create(**base)


def same_figures(preview):
    """Loading the same files again changes nothing: every figure after equals the figure before."""
    now, after = preview['now'], preview['marg']
    return {k: (now[k], after[k]) for k in now if now[k] != after[k]}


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


# ── Part 2: differences, choices, corrections on the screen ──────────────────────────────────────────────────────

@pytest.mark.django_db
def test_differences_are_listed_and_the_users_choice_is_loaded_and_remembered(shop):
    outlet, boss, client, _ = shop
    product = catalogue('KNEE CAP L')
    run = upload(client, outlet).json()
    diffs = run['preview']['problems']['differences']
    assert {k: v['count'] for k, v in diffs.items()} == {'hsn': 1, 'gst': 1, 'manufacturer': 1}
    page = client.get(f'/api/v1/inventory/marg-import/{run["id"]}/differences/?field=hsn').json()
    assert page['total'] == 1 and page['rows'][0]['mediflow'] == '9022' and page['rows'][0]['marg'] == '9021' and page['rows'][0]['use'] == 'marg'
    # keep MediFlow's HSN, take Marg's company; GST stays on the loader's rule (Marg's)
    r = choose(client, run['id'], use={'hsn': 'mediflow', 'manufacturer': 'marg'}).json()
    assert r['status'] == 'checked', r['error']
    assert r['choices']['use'] == {'hsn': 'mediflow', 'manufacturer': 'marg'}
    assert r['preview']['problems']['differences']['hsn']['useMediflow'] == 1
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    product.refresh_from_db()
    assert (product.hsn_code, product.gst_rate, product.manufacturer) == ('9022', D('5'), 'ACME')
    nxt = upload(client, outlet).json()
    assert nxt['choices']['use'] == {'hsn': 'mediflow', 'manufacturer': 'marg'}


@pytest.mark.django_db
def test_a_single_pick_counts_only_for_the_values_it_was_made_against(shop):
    outlet, boss, client, _ = shop
    catalogue('KNEE CAP L')
    run = upload(client, outlet).json()
    row = client.get(f'/api/v1/inventory/marg-import/{run["id"]}/differences/?field=gst').json()['rows'][0]
    r = choose(client, run['id'], use={'gst': 'each'}, picks={'gst': {row['key']: {'use': 'mediflow', 'mediflow': row['mediflow'], 'marg': row['marg']}}}).json()
    g = r['preview']['problems']['differences']['gst']
    assert (g['useMediflow'], g['unchosen']) == (1, 0)
    assert client.get(f'/api/v1/inventory/marg-import/{run["id"]}/differences/?field=gst').json()['rows'][0]['picked'] == 'mediflow'
    # Marg's value changed since the pick was made: the row needs choosing again (Marg's is used meanwhile)
    r = choose(client, run['id'], picks={'gst': {row['key']: {'use': 'mediflow', 'mediflow': row['mediflow'], 'marg': '18%'}}}).json()
    g = r['preview']['problems']['differences']['gst']
    assert (g['useMediflow'], g['unchosen']) == (0, 1)


@pytest.mark.django_db
def test_blanks_are_filled_from_mediflow_only_when_asked(shop):
    outlet, boss, client, sheets = shop
    sling = '<TALLYMESSAGE><STOCKITEM NAME="ARM SLING" RESERVEDNAME=""><PARENT>ACME</PARENT><BASEUNITS>TAB</BASEUNITS></STOCKITEM></TALLYMESSAGE>'
    sheets['TEST PHARMA'] = stock_sheet(walker_mrp=4500, extra=[('ARM SLING', 2, 50, 120)])
    catalogue('ARM SLING', hsn_code='9021', gst_rate=D('5'))
    run = upload(client, outlet, master=master_xml(extra=sling)).json()
    assert run['preview']['problems']['issues']['tax_missing']['count'] == 1
    r = choose(client, run['id'], fillBlanks=True).json()
    assert 'tax_missing' not in r['preview']['problems']['issues']
    assert r['preview']['problems']['filled'] == {'hsn': 1, 'gst': 1}


@pytest.mark.django_db
def test_corrections_typed_on_the_screen_are_used(shop):
    outlet, boss, client, _ = shop
    run = upload(client, outlet).json()
    bad = choose(client, run['id'], edits=[{'kind': 'tax_missing', 'product': 'WALKER BOOT', 'hsn': '12'}])
    assert bad.status_code == 400 and bad.json()['error']['code'] == 'BAD_CHOICE' and 'HSN' in bad.json()['error']['message']
    bad = choose(client, run['id'], edits=[{'kind': 'mrp_missing', 'product': 'WALKER BOOT', 'mrp': -4}])
    assert bad.status_code == 400
    r = choose(client, run['id'], edits=[{'kind': 'mrp_missing', 'product': 'WALKER BOOT', 'batch': '', 'mrp': 4500}]).json()
    assert r['status'] == 'checked' and 'mrp_missing' not in r['preview']['problems']['issues']
    assert r['choices']['edits'][0]['mrp'] == 4500
    assert apply(client, run['id'], outlet, accept=False).json()['status'] == 'done'
    assert Batch.objects.get(outlet=outlet, product__name='WALKER BOOT', is_active=True).mrp == D('4500')


@pytest.mark.django_db
def test_mediflows_mrp_of_the_same_batch_is_offered_never_filled_in_by_itself(shop):
    outlet, boss, client, _ = shop
    assert apply(client, upload(client, outlet).json()['id'], outlet).json()['status'] == 'done'
    Batch.objects.filter(outlet=outlet, product__name='WALKER BOOT', is_active=True).update(mrp=D('4000'))
    Batch.objects.filter(outlet=outlet, product__name='KNEE CAP L', is_active=True).update(mrp=D('300'))
    run = upload(client, outlet).json()
    p = run['preview']['problems']
    assert p['issues']['mrp_missing']['rows'][0]['suggest'] == 4000.0       # offered, the item is still "cannot be billed"
    assert p['differences']['mrp']['count'] == 1                            # Rs 300 here, Rs 310 in Marg
    r = choose(client, run['id'], use={'mrp': 'mediflow'}).json()
    assert apply(client, r['id'], outlet).json()['status'] == 'done'
    assert Batch.objects.get(outlet=outlet, product__name='KNEE CAP L', is_active=True).mrp == D('300')


# ── Part 3: one file at a time ───────────────────────────────────────────────────────────────────────────────────

@pytest.mark.django_db
def test_which_files_may_come_alone(shop):
    outlet, boss, client, _ = shop
    r = upload(client, outlet, only=('master',))
    assert r.status_code == 400 and 'alone changes nothing' in r.json()['error']['message']
    r = upload(client, outlet, only=('daybook',))
    assert r.status_code == 400 and 'choose the master file too' in r.json()['error']['message']
    r = upload(client, outlet, only=('master', 'daybook'))
    assert r.status_code == 400 and 'choose the stock report too' in r.json()['error']['message']
    r = client.post(f'/api/v1/inventory/marg-import/?outletId={outlet.id}', {}, format='multipart')
    assert r.status_code == 400 and 'at least one file' in r.json()['error']['message']
    assert not MargImportRun.objects.exists()


@pytest.mark.django_db
def test_stock_only_loads_the_stock_and_nothing_else(shop):
    outlet, boss, client, _ = shop
    catalogue('KNEE CAP L', hsn_code='9021', gst_rate=D('5'))
    run = upload(client, outlet, only=('stock',)).json()
    assert run['mode'] == 'stock' and run['status'] == 'checked', run['error']
    # no master file anywhere: HSN / GST come from MediFlow's products (only WALKER BOOT, a new product, has none)
    assert run['preview']['problems']['issues']['tax_missing']['count'] == 1
    assert run['preview']['problems']['notes'][0].startswith('No master file')
    assert run['preview']['marg']['saleBills'] == 0 and run['preview']['marg']['batches'] == 2
    assert not run['files']['accountant']
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    assert Batch.objects.filter(outlet=outlet, is_active=True).count() == 2
    assert not SaleInvoice.objects.filter(outlet=outlet).exists() and not Customer.objects.filter(outlet=outlet).exists()


@pytest.mark.django_db
def test_loading_the_same_files_again_changes_no_figure_in_any_mode(shop):
    outlet, boss, client, sheets = shop
    creditor = ('<TALLYMESSAGE><GROUP NAME="SUNDRY CREDITORS" RESERVEDNAME=""><PARENT>CURRENT LIABILITIES</PARENT></GROUP></TALLYMESSAGE>'
                '<TALLYMESSAGE><LEDGER NAME="ACME DIST" RESERVEDNAME=""><PARENT>SUNDRY CREDITORS</PARENT><OPENINGBALANCE>200.00</OPENINGBALANCE></LEDGER></TALLYMESSAGE>')
    sheets['TEST PHARMA'] = stock_sheet(supplier='ACME DIST')
    master = master_xml(extra=creditor)
    full = upload(client, outlet, master=master).json()
    assert apply(client, full['id'], outlet).json()['status'] == 'done'
    assert Batch.objects.filter(outlet=outlet, is_active=True, supplier__name='ACME DIST').count() == 2
    again = upload(client, outlet, master=master).json()
    assert again['mode'] == 'full' and same_figures(again['preview']) == {}
    stock = upload(client, outlet, only=('stock',)).json()
    assert stock['mode'] == 'stock' and list(stock['reused']) == ['master']
    assert same_figures(stock['preview']) == {}
    assert stock['preview']['now']['historyCost'] > 0
    with_master = upload(client, outlet, master=master, only=('master', 'stock')).json()
    assert with_master['mode'] == 'stock' and with_master['reused'] == {} and same_figures(with_master['preview']) == {}
    books = upload(client, outlet, only=('daybook',)).json()
    assert books['mode'] == 'books' and set(books['reused']) == {'master', 'stock'}
    assert books['status'] == 'checked', books['error']
    assert same_figures(books['preview']) == {}


@pytest.mark.django_db
def test_a_daybook_with_fewer_bills_needs_a_yes(shop):
    outlet, boss, client, _ = shop
    assert apply(client, upload(client, outlet).json()['id'], outlet).json()['status'] == 'done'
    run = upload(client, outlet, daybook=daybook_xml(bill='R9', day='20260701'), only=('daybook',)).json()
    assert run['status'] == 'checked', run['error']
    assert run['preview']['problems']['shorterBooks'] == {'nowBills': 1, 'nowFrom': '2026-06-01', 'margBills': 1, 'margFrom': '2026-07-01'}
    r = apply(client, run['id'], outlet)
    assert r.status_code == 400 and r.json()['error']['code'] == 'SHORTER_BOOKS'
    assert apply(client, run['id'], outlet, shorter=True).json()['status'] == 'done'
    assert list(SaleInvoice.objects.filter(outlet=outlet).values_list('invoice_no', flat=True)) == ['R9']


@pytest.mark.django_db
def test_a_job_queue_that_is_down_fails_the_run_at_once(shop, monkeypatch):
    outlet, boss, client, _ = shop
    from apps.inventory import tasks

    def down(*a, **k):
        raise ConnectionError('broker down')
    monkeypatch.setattr(tasks.marg_import_task, 'delay', down)
    r = upload(client, outlet).json()
    assert r['status'] == 'failed' and 'could not be reached' in r['error']
    assert client.get(f'/api/v1/inventory/marg-import/?outletId={outlet.id}').json()['busy'] is False



@pytest.mark.django_db
def test_a_new_product_gets_margs_pack_size_from_a_master_sent_with_the_stock(shop, monkeypatch):
    outlet, boss, client, sheets = shop
    strip = ('<TALLYMESSAGE><STOCKITEM NAME="DOLO 650 TAB" RESERVEDNAME=""><PARENT>ACME</PARENT><BASEUNITS>TAB</BASEUNITS>'
             '<ADDITIONALUNITS>STRIP</ADDITIONALUNITS><CONVERSION>10</CONVERSION><DENOMINATOR>1</DENOMINATOR></STOCKITEM></TALLYMESSAGE>')
    sheets['TEST PHARMA'] = stock_sheet(walker_mrp=4500, extra=[('DOLO 650 TAB', 2.5, 20, 30, 'D1')])
    run = upload(client, outlet, master=master_xml(extra=strip), only=('master', 'stock')).json()
    assert run['mode'] == 'stock' and run['status'] == 'checked', run['error']
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    b = Batch.objects.get(outlet=outlet, product__name='DOLO 650 TAB', is_active=True)
    assert (b.pack_size, b.qty_strips, b.qty_loose) == (10, 2, 5)


@pytest.mark.django_db
def test_counted_quantities_only_answer_the_stock_report_they_were_given_for(shop):
    outlet, boss, client, sheets = shop
    sheets['TEST PHARMA'] = stock_sheet(walker_mrp=4500, extra=[('ARM SLING', -2, 50, 120)])
    run = upload(client, outlet).json()
    assert run['preview']['problems']['issues']['negative_stock']['count'] == 1
    r = choose(client, run['id'], edits=[{'kind': 'negative_stock', 'product': 'ARM SLING', 'batch': '', 'stock': 4},
                                         {'kind': 'mrp_missing', 'product': 'ARM SLING', 'batch': '', 'mrp': 130}]).json()
    assert 'negative_stock' not in r['preview']['problems']['issues']
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    # the same report again: the count still answers it
    same = upload(client, outlet).json()
    assert 'negative_stock' not in same['preview']['problems']['issues']
    # a newer report (another day): the old count is not used, the row is asked again; the MRP answer stays
    sheets['NEWER'] = stock_sheet(walker_mrp=4500, extra=[('ARM SLING', -1, 50, 120)])
    newer = upload(client, outlet, stock='NEWER').json()
    assert newer['status'] == 'checked', newer['error']
    assert newer['preview']['problems']['issues']['negative_stock']['count'] == 1
    assert [e for e in newer['choices']['edits'] if e['product'] == 'ARM SLING'] == [{'kind': 'mrp_missing', 'product': 'ARM SLING', 'batch': '', 'mrp': 130}]



@pytest.mark.django_db
def test_pack_size_changes_are_shown_before_importing(shop):
    outlet, boss, client, sheets = shop
    product = catalogue('DOLO 650 TAB', drug_type='allopathy', pack_size=15, pack_unit='tablet', pack_type='strip', hsn_code='3004', gst_rate=D('12'))
    strip = ('<TALLYMESSAGE><STOCKITEM NAME="DOLO 650 TAB" RESERVEDNAME=""><PARENT>ACME</PARENT><BASEUNITS>TAB</BASEUNITS>'
             '<CONVERSION>10</CONVERSION></STOCKITEM></TALLYMESSAGE>')
    sheets['TEST PHARMA'] = stock_sheet(walker_mrp=4500, extra=[('DOLO 650 TAB', 2.5, 20, 30, 'D1')])
    run = upload(client, outlet, master=master_xml(extra=strip), only=('master', 'stock')).json()
    p = run['preview']['problems']
    assert p['sizeChanges'] == 1 and 'size' not in p['differences']          # told, not offered as a choice
    page = client.get(f'/api/v1/inventory/marg-import/{run["id"]}/differences/?field=size').json()
    assert page['label'] == "Pack size (Marg's is used)"
    assert (page['rows'][0]['mediflow'], page['rows'][0]['marg']) == ('strip of 15 tablet', 'strip of 10 tablet')
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    product.refresh_from_db()
    assert product.pack_size == 10
    b = Batch.objects.get(outlet=outlet, product=product, is_active=True)
    assert (b.pack_size, b.qty_strips, b.qty_loose) == (10, 2, 5)


# ── Update stock (keeps everything the outlet has) ───────────────────────────────────────────────────────────────

def working_outlet(outlet, boss):
    """An outlet that already sells in MediFlow: a bill, a customer, its own batches."""
    from apps.billing.tests.factories import make_test_invoice
    knee = catalogue('KNEE CAP L')
    pan = catalogue('PAN 40 TAB', drug_type='allopathy', pack_size=10, pack_unit='tablet', pack_type='strip', hsn_code='3004')
    def batch(product, no, strips, loose=0, mrp='310'):
        return Batch.objects.create(outlet=outlet, product=product, batch_no=no, expiry_date=date(2028, 1, 31), mrp=D(mrp),
                                    purchase_rate=D('100'), landing_rate=D('100'), pack_size=product.pack_size, pack_unit=product.pack_unit,
                                    pack_type=product.pack_type, qty_strips=strips, qty_loose=loose, is_active=True)
    kb = batch(knee, 'XL', 3)
    pb = batch(pan, 'P2', 8, mrp='120')
    Customer.objects.create(outlet=outlet, name='WALK IN', phone='9876500042')
    make_test_invoice(outlet, boss, paid=10)
    return kb, pb


def update(client, outlet, stock='TEST PHARMA', master=None):
    data = {'stock': io.BytesIO(stock.encode()), 'kind': 'update'}
    data['stock'].name = 'stock.xls'
    if master is not None:
        data['master'] = io.BytesIO(master.encode('latin-1'))
        data['master'].name = 'master.xml'
    return client.post(f'/api/v1/inventory/marg-import/?outletId={outlet.id}', data, format='multipart')


def stock_choose(client, run_id, **body):
    return client.post(f'/api/v1/inventory/marg-import/{run_id}/stock-choices/', body, format='json')


def rows(client, run_id, kind=''):
    return client.get(f'/api/v1/inventory/marg-import/{run_id}/stock-rows/?kind={kind}').json()['rows']


@pytest.mark.django_db
def test_update_works_on_an_outlet_in_use_and_deletes_nothing(shop):
    outlet, boss, client, _ = shop
    from apps.inventory.marg_import.run import lock_reason
    from apps.inventory.models import StockLedger
    kb, pb = working_outlet(outlet, boss)
    assert lock_reason(outlet)                              # a full import is refused here
    run = update(client, outlet).json()
    assert run['mode'] == 'update_stock' and run['status'] == 'checked', run['error']
    st = run['preview']['stock']
    assert st['counts'] == {'different': 1, 'new': 1, 'lookalike': 0, 'only_mediflow': 1, 'same': 0}
    # defaults: MediFlow's count kept, the batch only Marg has is added (it has no MRP: flagged)
    assert (st['changes'], st['needChoice'], st['addedWithoutMrp']) == (1, 0, 1)
    assert (st['now']['batches'], st['after']['batches']) == (2, 3)
    knee = rows(client, run['id'], 'different')[0]
    assert (knee['mediflowUnits'], knee['margUnits'], knee['choice']) == (3, 5, {'use': 'keep'})
    r = apply(client, run['id'], outlet, accept=False)
    assert r.json()['error']['code'] == 'OPEN_ISSUES'
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    kb.refresh_from_db(); pb.refresh_from_db()
    assert (kb.qty_strips, pb.qty_strips) == (3, 8)          # untouched
    walker = Batch.objects.get(outlet=outlet, product__name='WALKER BOOT')
    assert walker.qty_strips == 1 and walker.is_active
    row = StockLedger.objects.get(batch=walker)
    assert (row.txn_type, row.voucher_type, row.qty_in) == ('ADJUSTMENT_IN', 'Update from Marg', 1)
    assert SaleInvoice.objects.filter(outlet=outlet).count() == 1 and Customer.objects.filter(outlet=outlet, name='WALK IN').exists()
    assert lock_reason(outlet)                              # an update does not unlock a full import


@pytest.mark.django_db
def test_choices_move_the_totals_and_are_booked_as_adjustments(shop):
    outlet, boss, client, _ = shop
    from apps.inventory.models import StockAdjustment, StockLedger
    kb, pb = working_outlet(outlet, boss)
    run = update(client, outlet).json()
    knee = rows(client, run['id'], 'different')[0]
    pan = rows(client, run['id'], 'only_mediflow')[0]
    walker = rows(client, run['id'], 'new')[0]
    r = stock_choose(client, run['id'], rows={knee['key']: {'use': 'marg'}, pan['key']: {'use': 'zero'},
                                              walker['key']: {'use': 'add', 'mrp': 4500}}).json()
    st = r['stock']
    assert (st['changes'], st['addedWithoutMrp']) == (3, 0)
    assert st['after']['packs'] == st['now']['packs'] + 2 - 8 + 1
    assert st['after']['mrp'] == round(st['now']['mrp'] + 2 * 310 - 8 * 120 + 4500, 2)
    # a choice that is not possible here is refused in words
    bad = stock_choose(client, run['id'], rows={pan['key']: {'use': 'marg'}})            # Marg has no such batch
    assert bad.status_code == 400 and 'not possible' in bad.json()['error']['message']
    bad = stock_choose(client, run['id'], rows={knee['key']: {'use': 'own', 'units': -1}})
    assert bad.status_code == 400
    assert apply(client, run['id'], outlet, accept=False).json()['status'] == 'done'
    kb.refresh_from_db(); pb.refresh_from_db()
    assert (kb.qty_strips, pb.qty_strips, pb.qty_loose) == (5, 0, 0)
    assert Batch.objects.get(outlet=outlet, product__name='WALKER BOOT').mrp == D('4500')
    out = StockLedger.objects.filter(batch=pb, voucher_type='Update from Marg').get()
    assert (out.txn_type, out.qty_out) == ('ADJUSTMENT_OUT', 8)
    assert not StockAdjustment.objects.filter(outlet=outlet).exists()      # a count correction is not a GST write-off
    assert StockLedger.objects.filter(batch=kb, voucher_type='Update from Marg').get().qty_in == 2


@pytest.mark.django_db
def test_quick_buttons_and_rows_to_change(shop):
    outlet, boss, client, _ = shop
    working_outlet(outlet, boss)
    run = update(client, outlet).json()
    st = stock_choose(client, run['id'], bulk='marg').json()['stock']
    assert st['changes'] == 2                               # Marg's count for the different one + the new batch
    assert [r['product'] for r in rows(client, run['id'], 'changes')] == ['KNEE CAP L', 'WALKER BOOT']
    st = stock_choose(client, run['id'], bulk='marg_if_zero').json()['stock']
    assert st['changes'] == 1                               # MediFlow holds 3 of the knee cap: kept
    assert stock_choose(client, run['id'], bulk='everything').status_code == 400


@pytest.mark.django_db
def test_a_batch_that_looks_the_same_must_be_chosen(shop):
    outlet, boss, client, _ = shop
    kb, _ = working_outlet(outlet, boss)
    Batch.objects.filter(id=kb.id).update(batch_no='X-L')     # MediFlow typed it "X-L", Marg "XL"
    run = update(client, outlet).json()
    st = run['preview']['stock']
    assert st['counts']['lookalike'] == 1 and st['needChoice'] == 1
    r = apply(client, run['id'], outlet)
    assert r.status_code == 400 and r.json()['error']['code'] == 'NEEDS_CHOICE'
    like = rows(client, run['id'], 'lookalike')[0]
    assert (like['mediflowBatch'], like['batch']) == ('X-L', 'XL')
    stock_choose(client, run['id'], rows={like['key']: {'use': 'same_marg'}})
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    kb.refresh_from_db()
    assert kb.qty_strips == 5 and not Batch.objects.filter(outlet=outlet, batch_no='XL').exists()


@pytest.mark.django_db
def test_bulk_needs_decides_all_undecided_lookalikes_at_once(shop):
    outlet, boss, client, _ = shop
    kb, _ = working_outlet(outlet, boss)
    Batch.objects.filter(id=kb.id).update(batch_no='X-L')
    run = update(client, outlet).json()
    assert run['preview']['stock']['needChoice'] == 1
    assert stock_choose(client, run['id'], bulkNeeds='invalid').status_code == 400
    st = stock_choose(client, run['id'], bulkNeeds='keep').json()['stock']
    assert st['needChoice'] == 0
    assert apply(client, run['id'], outlet).json()['status'] == 'done'


@pytest.mark.django_db
def test_stock_sold_since_the_check_stops_the_update(shop):
    outlet, boss, client, _ = shop
    kb, _ = working_outlet(outlet, boss)
    run = update(client, outlet).json()
    knee = rows(client, run['id'], 'different')[0]
    stock_choose(client, run['id'], rows={knee['key']: {'use': 'marg'}})
    Batch.objects.filter(id=kb.id).update(qty_strips=2)        # a sale at the counter meanwhile
    r = apply(client, run['id'], outlet).json()
    assert r['status'] == 'failed' and 'sold or edited' in r['error']
    assert not Batch.objects.filter(outlet=outlet, product__name='WALKER BOOT').exists()     # nothing at all was kept
    kb.refresh_from_db()
    assert kb.qty_strips == 2


@pytest.mark.django_db
def test_a_new_product_is_created_with_margs_pack(shop):
    outlet, boss, client, sheets = shop
    working_outlet(outlet, boss)
    strip = ('<TALLYMESSAGE><STOCKITEM NAME="DOLO 650 TAB" RESERVEDNAME=""><PARENT>ACME</PARENT><BASEUNITS>TAB</BASEUNITS>'
             '<CONVERSION>10</CONVERSION></STOCKITEM></TALLYMESSAGE>')
    sheets['TEST PHARMA'] = stock_sheet(walker_mrp=4500, extra=[('DOLO 650 TAB', 2.5, 20, 30, 'D1')])
    run = update(client, outlet, master=master_xml(extra=strip)).json()
    dolo = next(r for r in rows(client, run['id'], 'new') if r['product'] == 'DOLO 650 TAB')
    assert dolo['newProduct'] and dolo['margUnits'] == 25 and dolo['margPack']['size'] == 10
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    b = Batch.objects.get(outlet=outlet, product__name='DOLO 650 TAB')
    assert (b.pack_size, b.qty_strips, b.qty_loose) == (10, 2, 5)


@pytest.mark.django_db
def test_the_active_batch_is_matched_not_a_retired_copy(shop):
    outlet, boss, client, _ = shop
    kb, _ = working_outlet(outlet, boss)
    Batch.objects.create(outlet=outlet, product=kb.product, batch_no='XL', expiry_date=date(2027, 1, 31), mrp=D('310'), purchase_rate=D('100'),
                         pack_size=1, pack_unit='piece', pack_type='box', qty_strips=0, qty_loose=0, is_active=False)
    Batch.objects.filter(id=kb.id).update(qty_strips=5)                     # the active copy agrees with Marg
    st = update(client, outlet).json()['preview']['stock']
    assert st['counts']['same'] == 1 and st['counts']['different'] == 0


@pytest.mark.django_db
def test_marg_count_in_another_pack_is_never_used_as_it_is(shop):
    outlet, boss, client, _ = shop
    kb, _ = working_outlet(outlet, boss)
    Batch.objects.filter(id=kb.id).update(pack_size=10, pack_unit='piece', pack_type='box')     # MediFlow: 3 boxes of 10
    run = update(client, outlet).json()
    knee = rows(client, run['id'], 'different')[0]
    assert knee['margFits'] is False and 'type the count' in knee['note']
    assert stock_choose(client, run['id'], bulk='marg').json()['stock']['changes'] == 1          # only the new batch; not this one
    bad = stock_choose(client, run['id'], rows={knee['key']: {'use': 'marg'}})
    assert bad.status_code == 400


@pytest.mark.django_db
def test_an_unclear_marg_quantity_is_never_added_on_a_guess(shop):
    outlet, boss, client, sheets = shop
    working_outlet(outlet, boss)
    strip = ('<TALLYMESSAGE><STOCKITEM NAME="DOLO 650 TAB" RESERVEDNAME=""><PARENT>ACME</PARENT><BASEUNITS>TAB</BASEUNITS>'
             '<CONVERSION>15</CONVERSION></STOCKITEM></TALLYMESSAGE>')
    sheets['TEST PHARMA'] = stock_sheet(walker_mrp=4500, extra=[('DOLO 650 TAB', 2.1, 20, 30, 'D1')])     # .1 of 15: 1 or 10 loose?
    run = update(client, outlet, master=master_xml(extra=strip)).json()
    st = run['preview']['stock']
    assert st['needChoice'] == 1
    dolo = rows(client, run['id'], 'needs')[0]
    assert dolo['product'] == 'DOLO 650 TAB' and dolo['unclear'] and dolo['choice'] is None
    assert stock_choose(client, run['id'], rows={dolo['key']: {'use': 'add'}}).status_code == 400
    st = stock_choose(client, run['id'], rows={dolo['key']: {'use': 'own', 'units': 31}}).json()['stock']
    assert st['needChoice'] == 0
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    b = Batch.objects.get(outlet=outlet, product__name='DOLO 650 TAB')
    assert (b.qty_strips, b.qty_loose) == (2, 1)


# ── Update customers, suppliers, ledgers and products ────────────────────────────────────────────────────────────

CREDITOR = ('<TALLYMESSAGE><GROUP NAME="SUNDRY CREDITORS" RESERVEDNAME=""><PARENT>CURRENT LIABILITIES</PARENT></GROUP></TALLYMESSAGE>'
            '<TALLYMESSAGE><LEDGER NAME="ACME DIST" RESERVEDNAME=""><PARENT>SUNDRY CREDITORS</PARENT><OPENINGBALANCE>200.00</OPENINGBALANCE>'
            '<PARTYGSTIN>27AAACA1234A1Z5</PARTYGSTIN></LEDGER></TALLYMESSAGE>')


def master_update(client, outlet, master=None, **extra):
    data = {'master': io.BytesIO((master or master_xml(extra=CREDITOR)).encode('latin-1')), 'kind': 'update_master'}
    data['master'].name = 'master.xml'
    for k, v in extra.items():
        data[k] = io.BytesIO(v.encode()); data[k].name = f'{k}.xls'
    return client.post(f'/api/v1/inventory/marg-import/?outletId={outlet.id}', data, format='multipart')


def mrows(client, run_id, kind='', typ=''):
    return client.get(f'/api/v1/inventory/marg-import/{run_id}/stock-rows/?kind={kind}&type={typ}').json()['rows']


@pytest.mark.django_db
def test_master_update_adds_what_is_new_and_deletes_nothing(shop):
    outlet, boss, client, _ = shop
    from apps.purchases.models import Distributor
    from apps.inventory.models import MasterProduct
    working_outlet(outlet, boss)
    knee = MasterProduct.objects.get(name='KNEE CAP L')
    bills = SaleInvoice.objects.filter(outlet=outlet).count()
    run = master_update(client, outlet).json()
    assert run['mode'] == 'update_master' and run['status'] == 'checked', run['error']
    m = run['preview']['master']
    assert m['byType']['customer']['new'] == 1 and m['byType']['supplier']['new'] == 1
    assert m['byType']['product']['new'] == 1 and m['byType']['product']['differ'] == 1          # WALKER BOOT new; knee cap differs
    assert m['needChoice'] == 0 and m['updates'] == 0                                             # differences: MediFlow's kept
    knee_row = mrows(client, run['id'], 'differ', 'product')[0]
    assert {d['field'] for d in knee_row['diffs']} == {'hsn', 'gst', 'company'}
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    shah = Ledger.objects.get(outlet=outlet, name='DR SHAH')
    assert shah.group.name == 'Sundry Debtors' and shah.linked_customer and (shah.opening_balance, shah.balance_type) == (D('500'), 'Dr')
    acme = Distributor.objects.get(outlet=outlet, name='ACME DIST')
    assert Ledger.objects.get(outlet=outlet, linked_distributor=acme).opening_balance == D('200')
    assert MasterProduct.objects.filter(name='WALKER BOOT').exists()
    knee.refresh_from_db()
    assert (knee.hsn_code, knee.gst_rate, knee.manufacturer) == ('9022', D('12'), 'OTHER CO')      # kept
    assert SaleInvoice.objects.filter(outlet=outlet).count() == bills and Customer.objects.filter(outlet=outlet, name='WALK IN').exists()
    # the same file again: everything is now "same" or kept, nothing to add
    again = master_update(client, outlet).json()['preview']['master']
    assert again['byType']['customer']['new'] == 0 and again['byType']['supplier']['new'] == 0 and again['changes'] == 0


@pytest.mark.django_db
def test_a_customer_that_may_be_the_same_must_be_chosen(shop):
    outlet, boss, client, _ = shop
    working_outlet(outlet, boss)
    # made in MediFlow: its ledger carries the mobile, Marg's does not
    c = Customer.objects.create(outlet=outlet, name='Dr Shah', phone='9876500050')
    from apps.accounts.models import LedgerGroup
    Ledger.objects.create(outlet=outlet, name='Dr Shah (9876500050)', group=LedgerGroup.objects.get(outlet=outlet, name='Sundry Debtors'),
                          linked_customer=c, opening_balance=D('75'), balance_type='Dr', current_balance=D('75'))
    run = master_update(client, outlet).json()
    m = run['preview']['master']
    assert m['needChoice'] == 1
    like = mrows(client, run['id'], 'needs')[0]
    assert (like['name'], like['mediflowName'], like['why']) == ('DR SHAH', 'Dr Shah (9876500050)', 'same name')
    r = apply(client, run['id'], outlet)
    assert r.status_code == 400 and r.json()['error']['code'] == 'NEEDS_CHOICE'
    choose = client.post(f'/api/v1/inventory/marg-import/{run["id"]}/stock-choices/', {'rows': {like['key']: {'use': 'same'}}}, format='json').json()
    assert choose['master']['needChoice'] == 0
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    assert not Ledger.objects.filter(outlet=outlet, name='DR SHAH').exists()             # not added twice
    assert Ledger.objects.get(outlet=outlet, name='Dr Shah (9876500050)').current_balance == D('75')     # balance untouched


@pytest.mark.django_db
def test_details_are_taken_from_marg_only_when_chosen(shop):
    outlet, boss, client, _ = shop
    from apps.inventory.models import MasterProduct
    working_outlet(outlet, boss)
    MasterProduct.objects.filter(name='KNEE CAP L').update(manufacturer='')
    run = master_update(client, outlet).json()
    st = client.post(f'/api/v1/inventory/marg-import/{run["id"]}/stock-choices/', {'bulkDiffer': 'fill', 'clearRows': True}, format='json').json()
    assert st['master']['updates'] == 1                     # only the empty company is filled
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    knee = MasterProduct.objects.get(name='KNEE CAP L')
    assert (knee.hsn_code, knee.manufacturer) == ('9022', 'ACME')
    run = master_update(client, outlet).json()
    client.post(f'/api/v1/inventory/marg-import/{run["id"]}/stock-choices/', {'bulkDiffer': 'marg'}, format='json')
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    knee.refresh_from_db()
    assert (knee.hsn_code, knee.gst_rate) == ('9021', D('5'))


@pytest.mark.django_db
def test_master_update_takes_only_the_master_file(shop):
    outlet, boss, client, _ = shop
    r = client.post(f'/api/v1/inventory/marg-import/?outletId={outlet.id}', {'kind': 'update_master'}, format='multipart')
    assert r.status_code == 400 and 'master file' in r.json()['error']['message']
    r = master_update(client, outlet, stock='TEST PHARMA')
    assert r.status_code == 400 and 'only the master file' in r.json()['error']['message']


@pytest.mark.django_db
def test_a_same_one_answer_is_remembered_for_that_pair_only(shop):
    outlet, boss, client, _ = shop
    from apps.accounts.models import LedgerGroup
    working_outlet(outlet, boss)
    c = Customer.objects.create(outlet=outlet, name='Dr Shah', phone='9876500050')
    mine = Ledger.objects.create(outlet=outlet, name='Dr Shah (9876500050)', group=LedgerGroup.objects.get(outlet=outlet, name='Sundry Debtors'), linked_customer=c)
    run = master_update(client, outlet).json()
    like = mrows(client, run['id'], 'needs')[0]
    client.post(f'/api/v1/inventory/marg-import/{run["id"]}/stock-choices/', {'rows': {like['key']: {'use': 'same'}}}, format='json')
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    nxt = master_update(client, outlet).json()
    assert nxt['preview']['master']['needChoice'] == 0                       # not asked again
    # a different MediFlow record with the same name later: the old answer does not count for it
    mine.delete()
    c2 = Customer.objects.create(outlet=outlet, name='Dr Shah', phone='9876500051')
    Ledger.objects.create(outlet=outlet, name='Dr Shah (9876500051)', group=LedgerGroup.objects.get(outlet=outlet, name='Sundry Debtors'), linked_customer=c2)
    assert master_update(client, outlet).json()['preview']['master']['needChoice'] == 1


# ── Update bills ─────────────────────────────────────────────────────────────────────────────────────────────────

def bill(no, day, mobile, party='CASH'):
    return f"""<TALLYMESSAGE><VOUCHER VCHTYPE="Sales" ACTION="Alter"><DATE>{day}</DATE><NARRATION>{no} {mobile}RAVI KUMAR</NARRATION><VOUCHERNUMBER>{no}</VOUCHERNUMBER>
<PARTYLEDGERNAME>{party}</PARTYLEDGERNAME>
<LEDGERENTRIES.LIST><LEDGERNAME>{party}</LEDGERNAME><AMOUNT>-1050.00</AMOUNT></LEDGERENTRIES.LIST>
<LEDGERENTRIES.LIST><LEDGERNAME>SGST SALES TAX 2.5 %</LEDGERNAME><AMOUNT>25.00</AMOUNT></LEDGERENTRIES.LIST>
<LEDGERENTRIES.LIST><LEDGERNAME>CGST SALES TAX 2.5 %</LEDGERNAME><AMOUNT>25.00</AMOUNT></LEDGERENTRIES.LIST>
<ALLINVENTORYENTRIES.LIST><STOCKITEMNAME>KNEE CAP L</STOCKITEMNAME><RATE>1050.00/TAB.</RATE><ACTUALQTY>1.000 TAB</ACTUALQTY><BILLEDQTY>1.000 TAB</BILLEDQTY>
<AMOUNT>1000.00</AMOUNT><ACCOUNTINGALLOCATIONS.LIST><TAXCLASSIFICATIONNAME>LS-GST 5 %</TAXCLASSIFICATIONNAME><LEDGERNAME>GST LOCAL SALES 5 %</LEDGERNAME><AMOUNT>1000.00</AMOUNT></ACCOUNTINGALLOCATIONS.LIST>
</ALLINVENTORYENTRIES.LIST></VOUCHER></TALLYMESSAGE>"""


def daybook_of(*bills_xml, company='TEST PHARMA'):
    return (f'<ENVELOPE><BODY><IMPORTDATA><REQUESTDESC><STATICVARIABLES><SVCURRENTCOMPANY>{company}</SVCURRENTCOMPANY></STATICVARIABLES>'
            f'</REQUESTDESC><REQUESTDATA>{"".join(bills_xml)}</REQUESTDATA></IMPORTDATA></BODY></ENVELOPE>')


def books_update(client, outlet, daybook):
    data = {'daybook': io.BytesIO(daybook.encode('latin-1')), 'kind': 'update_books'}
    data['daybook'].name = 'daybook.xml'
    return client.post(f'/api/v1/inventory/marg-import/?outletId={outlet.id}', data, format='multipart')


def counter_bill_like_r3(outlet, boss):
    """A bill the shop made in MediFlow on 2 June for the same person, medicine and amount as Marg's R3."""
    from datetime import datetime
    from apps.billing.tests.factories import make_test_invoice
    cust = Customer.objects.get(outlet=outlet, phone='9876500041')
    b = Batch.objects.get(outlet=outlet, product__name='KNEE CAP L', is_active=True)
    inv = make_test_invoice(outlet, boss, customer=cust, items=[{'batch': b, 'qty': 1, 'rate': 1050}], paid=1050)
    SaleInvoice.objects.filter(id=inv.id).update(invoice_date=datetime(2026, 6, 2, 18, 30))
    return inv


@pytest.mark.django_db
def test_bills_update_adds_new_bills_and_skips_the_rest(shop):
    outlet, boss, client, _ = shop
    assert apply(client, upload(client, outlet).json()['id'], outlet).json()['status'] == 'done'      # R1 loaded
    mine = counter_bill_like_r3(outlet, boss)
    cash = Ledger.objects.get(outlet=outlet, name='Cash')
    before = cash.current_balance
    run = books_update(client, outlet, daybook_of(bill('R1', '20260601', '9876500041'), bill('R2', '20260601', '9876500043'),
                                                  bill('R3', '20260602', '9876500041'))).json()
    assert run['mode'] == 'update_books' and run['status'] == 'checked', run['error']
    b = run['preview']['books']
    assert b['counts'] == {'lookalike': 1, 'new': 1, 'same': 1}
    assert b['changes'] == 1                                            # only R2: the look-alike is skipped by default
    assert b['gstFiledMonths'] == [{'month': '2026-06', 'documents': 1}]   # warned, not blocked
    like = mrows(client, run['id'], 'lookalike')[0]
    assert (like['number'], like['mediflow']['number'], like['choice']) == ('R3', mine.invoice_no, {'use': 'skip'})
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    assert sorted(SaleInvoice.objects.filter(outlet=outlet).values_list('invoice_no', flat=True)) == sorted(['R1', 'R2', mine.invoice_no])
    cash.refresh_from_db()
    assert cash.current_balance == before + D('1050')                  # the new bill's cash, once
    r2 = SaleInvoice.objects.get(outlet=outlet, invoice_no='R2')
    assert (r2.customer.phone, r2.customer.name) == ('9876500043', 'RAVI KUMAR')     # a new mobile becomes a customer


@pytest.mark.django_db
def test_add_all_look_alike_bills_holds_for_this_import_only(shop):
    outlet, boss, client, _ = shop
    assert apply(client, upload(client, outlet).json()['id'], outlet).json()['status'] == 'done'
    counter_bill_like_r3(outlet, boss)
    run = books_update(client, outlet, daybook_of(bill('R3', '20260602', '9876500041'))).json()
    r = client.post(f'/api/v1/inventory/marg-import/{run["id"]}/stock-choices/', {'bulkLike': 'add', 'clearRows': True}, format='json').json()
    assert r['books']['changes'] == 1
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    assert SaleInvoice.objects.filter(outlet=outlet, invoice_no='R3').exists()
    # the next import starts from "skip" again
    nxt = books_update(client, outlet, daybook_of(bill('R3', '20260603', '9876500041'))).json()
    assert nxt['choices']['bulkLike'] == 'skip'


@pytest.mark.django_db
def test_a_bill_for_a_customer_mediflow_lacks_asks_for_the_customers_update_first(shop):
    outlet, boss, client, _ = shop
    assert apply(client, upload(client, outlet).json()['id'], outlet).json()['status'] == 'done'
    run = books_update(client, outlet, daybook_of(bill('R7', '20260605', '9876500044', party='NEW DOCTOR'))).json()
    r = apply(client, run['id'], outlet).json()
    assert r['status'] == 'failed' and 'Update customers & products' in r['error']
    assert not SaleInvoice.objects.filter(outlet=outlet, invoice_no='R7').exists()


@pytest.mark.django_db
def test_bills_update_takes_only_the_daybook(shop):
    outlet, boss, client, _ = shop
    r = client.post(f'/api/v1/inventory/marg-import/?outletId={outlet.id}', {'kind': 'update_books'}, format='multipart')
    assert r.status_code == 400 and 'daybook' in r.json()['error']['message']


def receipt(no, day, party, amount):
    return f"""<TALLYMESSAGE><VOUCHER VCHTYPE="Receipt" ACTION="Alter"><DATE>{day}</DATE><NARRATION>received</NARRATION><VOUCHERNUMBER>{no}</VOUCHERNUMBER>
<PARTYLEDGERNAME>{party}</PARTYLEDGERNAME>
<LEDGERENTRIES.LIST><LEDGERNAME>CASH</LEDGERNAME><AMOUNT>-{amount}</AMOUNT></LEDGERENTRIES.LIST>
<LEDGERENTRIES.LIST><LEDGERNAME>{party}</LEDGERNAME><AMOUNT>{amount}</AMOUNT></LEDGERENTRIES.LIST></VOUCHER></TALLYMESSAGE>"""


@pytest.mark.django_db
def test_after_adding_the_same_daybook_has_nothing_left_to_add(shop):
    outlet, boss, client, _ = shop
    assert apply(client, upload(client, outlet).json()['id'], outlet).json()['status'] == 'done'
    counter_bill_like_r3(outlet, boss)
    day = daybook_of(bill('R1', '20260601', '9876500041'), bill('R2', '20260601', '9876500043'), bill('R3', '20260602', '9876500041'),
                     receipt('RC1', '20260603', 'DR SHAH', '200.00'))
    run = books_update(client, outlet, day).json()
    assert run['preview']['books']['changes'] == 2                       # R2 and the receipt
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    shah = Ledger.objects.get(outlet=outlet, name='DR SHAH')
    again = books_update(client, outlet, day).json()['preview']['books']
    assert again['changes'] == 0 and again['counts']['new'] == 0
    shah.refresh_from_db()
    assert shah.current_balance == D('300')                              # 500 opening - 200 received, once


@pytest.mark.django_db
def test_a_payment_collected_at_the_counter_is_found_for_a_marg_receipt(shop):
    outlet, boss, client, _ = shop
    import uuid
    from datetime import date as d
    from apps.accounts.models import JournalEntry, JournalLine
    assert apply(client, upload(client, outlet).json()['id'], outlet).json()['status'] == 'done'
    je = JournalEntry.objects.create(outlet=outlet, source_type='CREDIT_PAYMENT', source_id=uuid.uuid4(), date=d(2026, 6, 3), narration='Collected')
    JournalLine.objects.create(journal_entry=je, ledger=Ledger.objects.get(outlet=outlet, name='Cash'), debit_amount=D('200'), credit_amount=0)
    JournalLine.objects.create(journal_entry=je, ledger=Ledger.objects.get(outlet=outlet, name='DR SHAH'), debit_amount=0, credit_amount=D('200'))
    run = books_update(client, outlet, daybook_of(receipt('RC1', '20260603', 'DR SHAH', '200.00'))).json()
    b = run['preview']['books']
    assert b['counts']['lookalike'] == 1 and b['changes'] == 0           # not paid twice


@pytest.mark.django_db
def test_a_same_one_answer_lets_the_bills_find_mediflows_customer(shop):
    outlet, boss, client, _ = shop
    from apps.accounts.models import LedgerGroup
    working_outlet(outlet, boss)
    c = Customer.objects.create(outlet=outlet, name='Dr Shah', phone='9876500050')
    mine = Ledger.objects.create(outlet=outlet, name='Dr Shah (9876500050)', group=LedgerGroup.objects.get(outlet=outlet, name='Sundry Debtors'), linked_customer=c)
    run = master_update(client, outlet).json()
    like = mrows(client, run['id'], 'needs')[0]
    client.post(f'/api/v1/inventory/marg-import/{run["id"]}/stock-choices/', {'rows': {like['key']: {'use': 'same'}}}, format='json')
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    b = Batch.objects.get(outlet=outlet, product__name='KNEE CAP L', batch_no='XL')
    run = books_update(client, outlet, daybook_of(bill('R8', '20260606', '9876500050', party='DR SHAH'))).json()
    res = apply(client, run['id'], outlet).json()
    assert res['status'] == 'done', res['error']
    mine.refresh_from_db()
    assert mine.current_balance == D('1050')                             # the credit bill landed on MediFlow's own ledger
    assert SaleInvoice.objects.get(outlet=outlet, invoice_no='R8').customer == c
    assert b.qty_strips == Batch.objects.get(id=b.id).qty_strips         # stock untouched by old bills


@pytest.mark.django_db
def test_a_family_mobile_bill_goes_to_the_account_owner(shop):
    outlet, boss, client, _ = shop
    assert apply(client, upload(client, outlet).json()['id'], outlet).json()['status'] == 'done'
    owner = Customer.objects.get(outlet=outlet, phone='9876500041')
    Customer.objects.create(outlet=outlet, name='RAVI KUMAR WIFE', phone='9876500041', account_holder=owner, relationship='Wife')
    run = books_update(client, outlet, daybook_of(bill('R9', '20260607', '9876500041'))).json()
    assert apply(client, run['id'], outlet).json()['status'] == 'done'
    assert SaleInvoice.objects.get(outlet=outlet, invoice_no='R9').customer == owner


# ── Sai Medical's files (2026-11-30): a stock report without a Barcode column; MediFlow billing since a day ─────────

def test_a_stock_report_without_a_barcode_column_is_read():
    head = HEAD[:-1]                                    # Marg set up without the Barcode column (Sai Medical)
    def line(name, stock, cost, mrp, batch):
        r = [''] * 23
        r[0], r[1], r[2], r[3], r[8], r[9], r[10], r[11], r[13], r[16], r[18] = 'C', name, 'TAB.', stock, cost, stock * cost, mrp, cost, 'ACME', batch, '  -   -'
        return r
    sheet = files.parse_stock_rows([['SHOP' + ' ' * 40] + [''] * 22, ['STOCK REPORT AS ON DATE 30-11-2026'] + [''] * 22, head, [''] * 23,
                                    line('KNEE CAP L', 5.0, 100.0, 310.0, 'XL')])
    assert len(sheet.rows) == 1 and sheet.rows[0].mrp == D('310') and sheet.rows[0].sticker == ''
    no_mrp = [h if h != 'M.R.P.' else 'MRP X' for h in head]
    with pytest.raises(files.MargFileError, match="no 'M.R.P.' column"):
        files.parse_stock_rows([['SHOP'] + [''] * 22, ['STOCK REPORT AS ON DATE 30-11-2026'] + [''] * 22, no_mrp, line('A', 1.0, 1.0, 2.0, 'B')])


@pytest.mark.django_db
def test_a_bill_number_typed_without_its_dash_is_the_same_bill(shop):
    outlet, boss, client, _ = shop
    assert apply(client, upload(client, outlet).json()['id'], outlet).json()['status'] == 'done'      # R1 of 1 June
    run = books_update(client, outlet, daybook_of(bill('R-1', '20260601', '9876500041'))).json()
    assert run['preview']['books']['counts'] == {'lookalike': 0, 'new': 0, 'same': 1}


@pytest.mark.django_db
def test_marg_bills_from_the_day_mediflow_billing_started_are_skipped_by_default(shop):
    outlet, boss, client, _ = shop
    from apps.billing.tests.factories import make_test_invoice
    assert apply(client, upload(client, outlet).json()['id'], outlet).json()['status'] == 'done'
    make_test_invoice(outlet, boss, paid=10)                       # the shop bills in MediFlow from today
    today = date.today()
    run = books_update(client, outlet, daybook_of(bill('R2', '20260602', '9876500043'), bill('R3', today.strftime('%Y%m%d'), '9876500044'))).json()
    b = run['preview']['books']
    assert run['preview']['mediflowSince'] == today.isoformat() and b['since'] == today.isoformat()
    assert (b['changes'], b['sinceSkipped']) == (1, 1)              # June's bill is added; today's is skipped
    r = client.post(f'/api/v1/inventory/marg-import/{run["id"]}/stock-choices/', {'since': None}, format='json').json()
    assert r['books']['changes'] == 2 and r['since'] is None        # the user may take every day's bills
    assert client.post(f'/api/v1/inventory/marg-import/{run["id"]}/stock-choices/', {'since': 'yesterday'}, format='json').status_code == 400
