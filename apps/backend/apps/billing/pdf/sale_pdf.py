import math
from django.utils import timezone

from .common import (
    amount_in_words,
    fmt_amt,
    fmt_expiry,
    qr_data_uri,
    render_pdf_from_template,
    resolve_a4_columns,
    to_paise,
)

RIGHT_ALIGN_COLS = {'mrp', 'ptr', 'pts', 'amount', 'taxable'}
CENTER_ALIGN_COLS = {'sn', 'qty', 'b_qty', 'f_qty', 'disc', 'gst', 'exp', 'hsn'}


def _outlet_info(outlet, active_config: dict) -> dict:
    header_cfg = active_config.get('header') or {}
    footer_cfg = active_config.get('footer') or {}

    custom_text = (header_cfg.get('customText') or '').strip()
    is_legacy = custom_text.lower() in ('s.p.s manavata pharma', 'sps manavata pharma')
    store_name = (custom_text if (custom_text and not is_legacy) else None) or getattr(outlet, 'name', '') or 'PHARMACY'

    addr1 = getattr(outlet, 'address', '') or header_cfg.get('address') or ''
    city = getattr(outlet, 'city', '') or ''
    state = getattr(outlet, 'state', '') or ''
    pincode = getattr(outlet, 'pincode', '') or ''
    addr2 = ', '.join([p for p in (city, state, pincode) if p])

    phone = getattr(outlet, 'phone', '') or header_cfg.get('phone') or ''
    show_gstin = header_cfg.get('showGstin', True) is not False
    gstin = (getattr(outlet, 'gstin', '') or header_cfg.get('gstin') or '') if show_gstin else ''

    show_dl = header_cfg.get('showDrugLicense', True) is not False
    dl1 = getattr(outlet, 'dl20b', None) or header_cfg.get('dl20b')
    dl2 = getattr(outlet, 'dl21b', None) or header_cfg.get('dl21b')
    raw_dl = getattr(outlet, 'drug_license_no', '') or ''
    if dl1 and dl2:
        dl_str = f'20B: {dl1} | 21B: {dl2}'
    elif dl1:
        dl_str = f'20B: {dl1}'
    elif dl2:
        dl_str = f'21B: {dl2}'
    else:
        dl_str = raw_dl

    raw_bank = footer_cfg.get('bankDetails') or getattr(outlet, 'bank_details', '') or ''
    bank_details = '' if 'Bank: HDFC, A/C: 1234' in raw_bank else raw_bank

    return {
        'store_name': store_name,
        'tagline': getattr(outlet, 'invoice_header', '') or '',
        'addr1': addr1,
        'addr2': addr2,
        'phone': phone,
        'gstin': gstin,
        'dl_str': dl_str if show_dl else '',
        'logo_url': getattr(outlet, 'logo_url', '') if header_cfg.get('showLogo', True) is not False else '',
        'bank_details': bank_details,
        'terms': footer_cfg.get('terms') or getattr(outlet, 'terms', '') or '',
        'upi_id': footer_cfg.get('upiId') or getattr(outlet, 'upi_id', '') or '',
        'bottom_footer': getattr(outlet, 'invoice_footer', '') or 'Thank You For Your Visit • Wish You A Speedy Recovery',
    }


def _page_css(paper: str) -> dict:
    p = (paper or 'a4').lower()
    if p in ('half-wide', 'a5', 'a5-landscape'):
        base_m, page_h, page_size, scale_class = 4.0, 148.0, 'A5 landscape', 'paper-a5'
    elif p in ('half-narrow', 'a5-portrait'):
        base_m, page_h, page_size, scale_class = 4.0, 210.0, 'A5 portrait', 'paper-a5-portrait'
    else:
        base_m, page_h, page_size, scale_class = 5.0, 210.0, 'A4 landscape', 'paper-a4'

    min_h = max(80.0, page_h - (2 * base_m) - 6.0)
    return {
        'page_size': page_size,
        'margin': f'{base_m:g}mm',
        'frame_min_height': f'{min_h:g}mm',
        'scale_class': scale_class,
    }


def _build_rows_and_totals(raw_items: list, is_wholesale: bool, grand_total_val: float, subtotal_val: float, is_igst: bool):
    rows_out = []
    tax_summary = {}
    total_taxable = 0.0
    total_cgst = 0.0
    total_sgst = 0.0
    total_qty = 0.0
    lines_total = 0.0
    mrp_total = 0.0

    for idx, it in enumerate(raw_items, start=1):
        pack_size = float(it['pack_size'] or 1)
        qty_strips = float(it['qty_strips'] or 0)
        qty_loose = float(it['qty_loose'] or 0)
        qty = qty_strips + (qty_loose / pack_size)
        free_qty = int(it['free_qty'] or 0)
        mrp = float(it['mrp'] or 0)
        ptr = float(it['ptr'] if is_wholesale else (it['rate'] or it['ptr'] or 0))
        pts = float(it['pts'] or ptr)
        gst_pct = float(it['gst_rate'] or 0)
        disc = round(float(it['discount_pct'] or 0), 2)

        net = float(it['rate'] or it['ptr'] or 0) * qty * (1 + gst_pct / 100.0 if is_wholesale else 1.0)
        amount = float(it['total_amount'] if it['total_amount'] is not None else net)
        taxable = float(it['taxable_amount'] if it['taxable_amount'] is not None else (amount / (1 + gst_pct / 100.0)))
        gst_amount = amount - taxable

        gst_paise = round(gst_amount * 100)
        cgst = math.floor(gst_paise / 2) / 100.0
        sgst = (gst_paise - math.floor(gst_paise / 2)) / 100.0

        rate_str = f'{gst_pct:.2f}'
        if rate_str not in tax_summary:
            tax_summary[rate_str] = {'rate': rate_str, 'taxable': 0.0, 'cgst': 0.0, 'sgst': 0.0}
        tax_summary[rate_str]['taxable'] += taxable
        tax_summary[rate_str]['cgst'] += cgst
        tax_summary[rate_str]['sgst'] += sgst

        total_taxable += taxable
        total_cgst += cgst
        total_sgst += sgst
        total_qty += (qty_strips * pack_size + qty_loose) if pack_size else qty_strips
        lines_total += amount
        mrp_total += to_paise(mrp * qty)

        if qty_strips > 0 or qty_loose > 0:
            parts = []
            if qty_strips > 0:
                parts.append(f'{int(qty_strips) if qty_strips.is_integer() else qty_strips} S')
            if qty_loose > 0:
                parts.append(f'{int(qty_loose) if qty_loose.is_integer() else qty_loose} L')
            qty_str = ' '.join(parts)
        else:
            qty_str = f'{int(qty) if qty.is_integer() else qty}'

        comp = (it.get('composition') or '').strip()
        mfg = (it.get('manufacturer') or '')[:5].upper()
        meta = f'{comp} • {mfg}' if (comp and mfg) else (comp or mfg)

        rows_out.append({
            'sn': idx,
            'name': it['name'] or '—',
            'meta': meta,
            'hsn': it.get('hsn_code') or '—',
            'batch': it.get('batch_no') or '—',
            'exp': fmt_expiry(it.get('expiry_date')),
            'qty': qty_str,
            'b_qty': qty_str,
            'f_qty': free_qty,
            'mrp': fmt_amt(mrp),
            'ptr': fmt_amt(ptr),
            'pts': fmt_amt(pts),
            'disc': f'{disc:g}%',
            'gst': f'{gst_pct:g}%',
            'taxable': fmt_amt(taxable),
            'amount': fmt_amt(amount),
        })

    lines_total = to_paise(lines_total)
    mrp_total = to_paise(mrp_total)
    gap = 0.0 if not raw_items else to_paise(grand_total_val - lines_total)
    unlisted_discount = -gap if gap < -1 else 0.0
    adjustment = gap if gap > 1 else 0.0
    round_off = gap if abs(gap) <= 1 else 0.0
    at_mrp = (not is_wholesale) and (mrp_total > lines_total)
    before_discount = subtotal_val if not raw_items else (mrp_total if at_mrp else lines_total)
    discount_amt = 0.0 if (is_wholesale or not raw_items) else to_paise(before_discount - lines_total + unlisted_discount)

    tax_rows = [
        {
            'rate': v['rate'],
            'taxable': fmt_amt(v['taxable']),
            'cgst': fmt_amt(v['cgst']),
            'sgst': fmt_amt(v['sgst']),
            'igst': fmt_amt(v['cgst'] + v['sgst']),
        }
        for v in tax_summary.values()
    ]

    return {
        'rows': rows_out,
        'item_count': len(raw_items),
        'total_qty': int(total_qty) if float(total_qty).is_integer() else round(total_qty, 2),
        'tax_rows': tax_rows,
        'total_taxable': fmt_amt(total_taxable),
        'total_cgst': fmt_amt(total_cgst),
        'total_sgst': fmt_amt(total_sgst),
        'total_gst': fmt_amt(total_cgst + total_sgst),
        'at_mrp': at_mrp,
        'before_discount': fmt_amt(before_discount),
        'discount_amt': fmt_amt(discount_amt),
        'unlisted_discount': fmt_amt(unlisted_discount) if unlisted_discount > 0 else '',
        'adjustment': (f'{"-" if adjustment < 0 else "+"}₹{fmt_amt(abs(adjustment))}') if adjustment > 0 else '',
        'round_off': (f'{"-" if round_off < 0 else "+"}₹{fmt_amt(abs(round_off))}') if abs(round_off) >= 0.005 else '',
        'grand_total': fmt_amt(grand_total_val),
        'amount_in_words': amount_in_words(grand_total_val),
        'is_igst': is_igst,
    }


def _print_config(outlet, is_wholesale: bool) -> dict:
    from apps.core.models import OutletSettings
    settings_obj = OutletSettings.objects.filter(outlet=outlet).first()
    if not settings_obj:
        return {}
    return (settings_obj.print_settings_wholesale if is_wholesale else settings_obj.print_settings_retail) or {}


def _sale_context(sale_invoice, paper: str = 'a4') -> dict:
    outlet = sale_invoice.outlet
    is_wholesale = (sale_invoice.sale_type or 'RETAIL').upper() == 'WHOLESALE'
    active_config = _print_config(outlet, is_wholesale)
    columns = resolve_a4_columns(active_config.get('columns'), is_wholesale)

    sale_items = list(sale_invoice.items.select_related('batch__product', 'schedule_h_register').all())
    sched_rec = next((si.schedule_h_register for si in sale_items if hasattr(si, 'schedule_h_register')), None)

    raw_items = []
    for si in sale_items:
        prod = si.batch.product if si.batch and si.batch.product_id else None
        raw_items.append({
            'name': si.product_name,
            'composition': si.composition or (prod.composition if prod else ''),
            'manufacturer': prod.manufacturer if prod else '',
            'hsn_code': si.hsn_code or (prod.hsn_code if prod else ''),
            'batch_no': si.batch_no,
            'expiry_date': si.expiry_date,
            'pack_size': si.pack_size or 1,
            'qty_strips': si.qty_strips,
            'qty_loose': si.qty_loose,
            'free_qty': 0,
            'mrp': si.mrp,
            'rate': si.rate,
            'ptr': si.applied_ptr if si.applied_ptr is not None else si.rate,
            'pts': si.applied_pts or 0,
            'discount_pct': si.discount_pct,
            'gst_rate': si.gst_rate,
            'taxable_amount': si.taxable_amount,
            'total_amount': si.total_amount,
        })

    inv_dt = sale_invoice.invoice_date or sale_invoice.created_at
    local_dt = timezone.localtime(inv_dt) if timezone.is_aware(inv_dt) else inv_dt
    inv_time = '' if (local_dt.hour == 0 and local_dt.minute == 0 and local_dt.second == 0) else local_dt.strftime('%I:%M %p')

    customer = sale_invoice.customer
    cust_name = (
        (sale_invoice.patient.name if sale_invoice.patient_id else None)
        or (sched_rec.patient_name if sched_rec else None)
        or (customer.name if customer else None)
        or sale_invoice.walk_in_name
        or 'Cash Customer'
    )
    doctor_name = (
        (sched_rec.doctor_name if sched_rec else None)
        or (sale_invoice.doctor.name if sale_invoice.doctor_id else None)
        or 'Self'
    )

    calc = _build_rows_and_totals(
        raw_items,
        is_wholesale=is_wholesale,
        grand_total_val=float(sale_invoice.grand_total or 0),
        subtotal_val=float(sale_invoice.subtotal or 0),
        is_igst=float(sale_invoice.igst_amount or 0) > 0,
    )

    outlet_ctx = _outlet_info(outlet, active_config)
    upi_id = outlet_ctx.get('upi_id') or ''
    upi_qr_uri = ''
    if upi_id:
        from urllib.parse import quote
        amt = float(sale_invoice.grand_total or 0)
        upi_payload = f'upi://pay?pa={quote(upi_id)}&pn={quote(outlet_ctx["store_name"])}&am={amt:.2f}&cu=INR&tn={quote(sale_invoice.invoice_no or "")}'
        upi_qr_uri = qr_data_uri(upi_payload)
    einvoice_qr_uri = qr_data_uri(getattr(sale_invoice, 'qr_code', '') or '') if is_wholesale else ''

    context = {
        **_page_css(paper),
        'outlet': outlet_ctx,
        'upi_qr_uri': upi_qr_uri,
        'einvoice_qr_uri': einvoice_qr_uri,
        'is_wholesale': is_wholesale,
        'sale_type_label': 'Wholesale' if is_wholesale else 'Retail',
        'buyer_section_title': 'Bill To / Buyer Details' if is_wholesale else 'Bill To / Patient Details',
        'col1_width': '35%' if is_wholesale else '40%',
        'col3_width': '30%' if is_wholesale else '25%',
        'subtotal_label': 'MRP Total' if calc['at_mrp'] else 'Subtotal',
        'is_quotation': False,
        'doc_title': 'TAX INVOICE',
        'doc_number': sale_invoice.invoice_no,
        'doc_date': local_dt.strftime('%d-%b-%Y'),
        'doc_time': inv_time,
        'eway_bill_no': sale_invoice.eway_bill_no or '',
        'customer_name': cust_name,
        'customer_address': (sched_rec.patient_address if sched_rec else None) or (customer.address if customer else None) or '—',
        'customer_phone': (customer.phone if customer else None) or '—',
        'customer_gstin': (customer.gstin if customer else None) or '—',
        'place_of_supply': sale_invoice.place_of_supply or '',
        'doctor_name': doctor_name,
        'billed_by': (sale_invoice.billed_by.name if sale_invoice.billed_by_id else None) or 'Authorized Signatory',
        'columns': columns,
        'right_cols': RIGHT_ALIGN_COLS,
        'center_cols': CENTER_ALIGN_COLS,
        **calc,
    }
    return context


def render_sale_html(sale_invoice, paper: str = 'a4') -> str:
    from django.template.loader import render_to_string
    return render_to_string('billing/pdf/sale_invoice.html', _sale_context(sale_invoice, paper=paper))


def render_sale_pdf(sale_invoice, paper: str = 'a4') -> bytes:
    return render_pdf_from_template('billing/pdf/sale_invoice.html', _sale_context(sale_invoice, paper=paper))


def _quotation_context(quotation, paper: str = 'a4') -> dict:
    outlet = quotation.outlet
    is_wholesale = (quotation.sale_type or 'RETAIL').upper() == 'WHOLESALE'
    active_config = _print_config(outlet, is_wholesale)
    columns = resolve_a4_columns(active_config.get('columns'), is_wholesale)

    q_items = list(quotation.items.select_related('batch__product').all())
    raw_items = []
    for qi in q_items:
        prod = qi.batch.product if qi.batch and qi.batch.product_id else None
        raw_items.append({
            'name': qi.medicine_name,
            'composition': prod.composition if prod else '',
            'manufacturer': prod.manufacturer if prod else '',
            'hsn_code': qi.hsn_code or (prod.hsn_code if prod else ''),
            'batch_no': qi.batch_no,
            'expiry_date': qi.expiry_date,
            'pack_size': qi.pack_size or 1,
            'qty_strips': qi.qty_strips,
            'qty_loose': qi.qty_loose,
            'free_qty': qi.free_qty_strips,
            'mrp': qi.mrp,
            'rate': qi.rate or qi.sale_rate,
            'ptr': qi.ptr or qi.rate,
            'pts': qi.pts or 0,
            'discount_pct': qi.discount_pct,
            'gst_rate': qi.gst_rate,
            'taxable_amount': qi.taxable_amount,
            'total_amount': qi.total_amount,
        })

    q_dt = quotation.created_at
    local_dt = timezone.localtime(q_dt) if timezone.is_aware(q_dt) else q_dt
    q_time = '' if (local_dt.hour == 0 and local_dt.minute == 0 and local_dt.second == 0) else local_dt.strftime('%I:%M %p')
    customer = quotation.customer

    calc = _build_rows_and_totals(
        raw_items,
        is_wholesale=is_wholesale,
        grand_total_val=float(quotation.grand_total or 0),
        subtotal_val=float(quotation.subtotal or 0),
        is_igst=float(quotation.igst_amount or 0) > 0,
    )

    outlet_ctx = _outlet_info(outlet, active_config)
    upi_id = outlet_ctx.get('upi_id') or ''
    upi_qr_uri = ''
    if upi_id:
        from urllib.parse import quote
        amt = float(quotation.grand_total or 0)
        upi_payload = f'upi://pay?pa={quote(upi_id)}&pn={quote(outlet_ctx["store_name"])}&am={amt:.2f}&cu=INR&tn={quote(quotation.quotation_no or "")}'
        upi_qr_uri = qr_data_uri(upi_payload)

    context = {
        **_page_css(paper),
        'outlet': outlet_ctx,
        'upi_qr_uri': upi_qr_uri,
        'einvoice_qr_uri': '',
        'is_wholesale': is_wholesale,
        'sale_type_label': 'Wholesale' if is_wholesale else 'Retail',
        'buyer_section_title': 'Bill To / Buyer Details' if is_wholesale else 'Bill To / Patient Details',
        'col1_width': '35%' if is_wholesale else '40%',
        'col3_width': '30%' if is_wholesale else '25%',
        'subtotal_label': 'MRP Total' if calc['at_mrp'] else 'Subtotal',
        'is_quotation': True,
        'doc_title': 'QUOTATION',
        'doc_number': quotation.quotation_no,
        'doc_date': local_dt.strftime('%d-%b-%Y'),
        'doc_time': q_time,
        'eway_bill_no': '',
        'customer_name': (customer.name if customer else None) or 'Cash Customer',
        'customer_address': (customer.address if customer else None) or '—',
        'customer_phone': (customer.phone if customer else None) or '—',
        'customer_gstin': (customer.gstin if customer else None) or '—',
        'place_of_supply': '',
        'doctor_name': (
            (quotation.doctor.name if getattr(quotation, 'doctor_id', None) else None)
            or getattr(quotation, 'doctor_name', None)
            or 'Self'
        ),
        'billed_by': (quotation.created_by.name if getattr(quotation, 'created_by_id', None) else None) or 'Authorized Signatory',
        'columns': columns,
        'right_cols': RIGHT_ALIGN_COLS,
        'center_cols': CENTER_ALIGN_COLS,
        **calc,
    }
    return context


def render_quotation_html(quotation, paper: str = 'a4') -> str:
    from django.template.loader import render_to_string
    return render_to_string('billing/pdf/sale_invoice.html', _quotation_context(quotation, paper=paper))


def render_quotation_pdf(quotation, paper: str = 'a4') -> bytes:
    return render_pdf_from_template('billing/pdf/sale_invoice.html', _quotation_context(quotation, paper=paper))
