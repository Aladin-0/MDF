from django.utils import timezone
from .common import amount_in_words, fmt_amt, fmt_expiry, render_pdf_from_template


def _outlet_letterhead(outlet) -> dict:
    return {
        'name': getattr(outlet, 'name', '') or 'MediFlow Pharmacy',
        'address': getattr(outlet, 'address', '') or '',
        'city': getattr(outlet, 'city', '') or '',
        'state': getattr(outlet, 'state', '') or '',
        'phone': getattr(outlet, 'phone', '') or '',
        'gstin': getattr(outlet, 'gstin', '') or '',
        'drug_license_no': getattr(outlet, 'drug_license_no', '') or '',
        'logo_url': getattr(outlet, 'logo_url', '') or '',
    }


def render_purchase_pdf(purchase_invoice) -> bytes:
    outlet = purchase_invoice.outlet
    dist = purchase_invoice.distributor
    items = list(purchase_invoice.items.select_related('master_product', 'batch').all())

    rows = []
    gst_summary = {}
    for idx, it in enumerate(items, start=1):
        prod = it.master_product
        name = prod.name if prod else (getattr(it, 'product_name', '') or '—')
        hsn = prod.hsn_code if prod else ''
        gst_pct = float(it.gst_rate or 0)
        taxable = float(it.taxable_amount or 0)
        gst_amt = float(it.gst_amount or 0)
        rate_key = f'{gst_pct:.2f}'
        if rate_key not in gst_summary:
            gst_summary[rate_key] = {'rate': rate_key, 'taxable': 0.0, 'gst': 0.0}
        gst_summary[rate_key]['taxable'] += taxable
        gst_summary[rate_key]['gst'] += gst_amt

        rows.append({
            'sn': idx,
            'name': name,
            'hsn': hsn or '—',
            'batch': it.batch_no or '—',
            'exp': fmt_expiry(it.expiry_date),
            'qty': it.qty or 0,
            'free': it.free_qty or 0,
            'mrp': fmt_amt(it.mrp),
            'rate': fmt_amt(it.purchase_rate),
            'disc': f'{float(it.discount_pct or 0):g}%',
            'gst': f'{gst_pct:g}%',
            'amount': fmt_amt(it.total_amount),
        })

    inv_date = purchase_invoice.invoice_date or purchase_invoice.created_at
    date_str = inv_date.strftime('%d-%b-%Y') if hasattr(inv_date, 'strftime') else str(inv_date)

    context = {
        'outlet': _outlet_letterhead(outlet),
        'invoice_no': purchase_invoice.invoice_no or str(purchase_invoice.id)[:8],
        'invoice_date': date_str,
        'due_date': purchase_invoice.due_date.strftime('%d-%b-%Y') if purchase_invoice.due_date else '',
        'purchase_type': (purchase_invoice.purchase_type or 'credit').upper(),
        'supplier_name': dist.name if dist else (purchase_invoice.ocr_distributor_name or '—'),
        'supplier_gstin': (dist.gstin if dist else purchase_invoice.ocr_distributor_gstin) or '—',
        'supplier_phone': (dist.phone if dist else purchase_invoice.ocr_distributor_phone) or '—',
        'supplier_address': (dist.address if dist else purchase_invoice.ocr_distributor_address) or '—',
        'rows': rows,
        'tax_rows': [
            {'rate': v['rate'], 'taxable': fmt_amt(v['taxable']), 'gst': fmt_amt(v['gst'])}
            for v in gst_summary.values()
        ],
        'subtotal': fmt_amt(purchase_invoice.subtotal),
        'discount': fmt_amt(purchase_invoice.discount_amount),
        'taxable': fmt_amt(purchase_invoice.taxable_amount),
        'gst_amount': fmt_amt(purchase_invoice.gst_amount),
        'freight': fmt_amt(purchase_invoice.freight),
        'round_off': fmt_amt(purchase_invoice.round_off),
        'grand_total': fmt_amt(purchase_invoice.grand_total),
        'amount_paid': fmt_amt(purchase_invoice.amount_paid),
        'outstanding': fmt_amt(purchase_invoice.outstanding),
        'amount_in_words': amount_in_words(purchase_invoice.grand_total),
        'notes': purchase_invoice.notes or '',
    }
    return render_pdf_from_template('billing/pdf/purchase_invoice.html', context)


def render_sale_return_pdf(sale_return) -> bytes:
    outlet = sale_return.outlet
    orig = sale_return.original_sale
    cust = orig.customer if orig else None
    items = list(sale_return.items.all())

    rows = []
    for idx, it in enumerate(items, start=1):
        rows.append({
            'sn': idx,
            'name': it.product_name,
            'batch': it.batch_no or '—',
            'qty': f'{it.qty_returned_strips} S' + (f' {it.qty_returned_loose} L' if it.qty_returned_loose else '') if (it.qty_returned_strips or it.qty_returned_loose) else str(it.qty_returned),
            'rate': fmt_amt(it.return_rate),
            'amount': fmt_amt(it.total_amount),
        })

    context = {
        'doc_title': 'CREDIT NOTE / SALE RETURN',
        'accent': '#dc2626',
        'outlet': _outlet_letterhead(outlet),
        'doc_no': sale_return.return_no,
        'doc_date': sale_return.return_date.strftime('%d-%b-%Y') if sale_return.return_date else '',
        'ref_label': 'Original Invoice',
        'ref_no': orig.invoice_no if orig else 'Manual Override',
        'party_label': 'Customer',
        'party_name': cust.name if cust else 'Walk-in Customer',
        'party_phone': cust.phone if cust else '—',
        'mode_label': 'Refund Mode',
        'mode_val': (sale_return.refund_mode or '').replace('_', ' ').upper(),
        'reason': sale_return.reason or '',
        'rows': rows,
        'deduction': fmt_amt(sale_return.deduction_amount) if float(sale_return.deduction_amount or 0) > 0 else '',
        'total_amount': fmt_amt(sale_return.total_amount),
        'amount_in_words': amount_in_words(sale_return.total_amount),
    }
    return render_pdf_from_template('billing/pdf/return_note.html', context)


def render_purchase_return_pdf(debit_note) -> bytes:
    outlet = debit_note.outlet
    dist = debit_note.distributor
    orig = getattr(debit_note, 'purchase_invoice', None)
    items = list(debit_note.items.all())

    rows = []
    for idx, it in enumerate(items, start=1):
        rows.append({
            'sn': idx,
            'name': getattr(it, 'product_name', '') or (it.batch.product.name if getattr(it, 'batch', None) and it.batch.product else '—'),
            'batch': getattr(it, 'batch_no', '') or (it.batch.batch_no if getattr(it, 'batch', None) else '—'),
            'qty': str(getattr(it, 'qty_returned', getattr(it, 'quantity', 0))),
            'rate': fmt_amt(getattr(it, 'rate', getattr(it, 'purchase_rate', 0))),
            'amount': fmt_amt(getattr(it, 'total_amount', getattr(it, 'amount', 0))),
        })

    dn_date = getattr(debit_note, 'return_date', None) or getattr(debit_note, 'created_at', None)
    date_str = dn_date.strftime('%d-%b-%Y') if hasattr(dn_date, 'strftime') else str(dn_date or '')

    context = {
        'doc_title': 'DEBIT NOTE / PURCHASE RETURN',
        'accent': '#2563eb',
        'outlet': _outlet_letterhead(outlet),
        'doc_no': debit_note.debit_note_no,
        'doc_date': date_str,
        'ref_label': 'Original Purchase',
        'ref_no': orig.invoice_no if orig else '—',
        'party_label': 'Distributor',
        'party_name': dist.name if dist else '—',
        'party_phone': dist.phone if dist else '—',
        'mode_label': 'Status',
        'mode_val': (getattr(debit_note, 'status', '') or 'ISSUED').upper(),
        'reason': getattr(debit_note, 'reason', '') or '',
        'rows': rows,
        'deduction': '',
        'total_amount': fmt_amt(debit_note.total_amount),
        'amount_in_words': amount_in_words(debit_note.total_amount),
    }
    return render_pdf_from_template('billing/pdf/return_note.html', context)
