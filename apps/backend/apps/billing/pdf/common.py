from decimal import Decimal
import math
from django.template.loader import render_to_string

_ONES = [
    '', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine',
    'Ten', 'Eleven', 'Twelve', 'Thirteen', 'Fourteen', 'Fifteen', 'Sixteen',
    'Seventeen', 'Eighteen', 'Nineteen',
]
_TENS = ['', '', 'Twenty', 'Thirty', 'Forty', 'Fifty', 'Sixty', 'Seventy', 'Eighty', 'Ninety']


def _to_words(n: int) -> str:
    if n <= 0:
        return ''
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + (' ' + _ONES[n % 10] if n % 10 else '')
    if n < 1000:
        return _ONES[n // 100] + ' Hundred' + (' ' + _to_words(n % 100) if n % 100 else '')
    if n < 100000:
        return _to_words(n // 1000) + ' Thousand' + (' ' + _to_words(n % 1000) if n % 1000 else '')
    if n < 10000000:
        return _to_words(n // 100000) + ' Lakh' + (' ' + _to_words(n % 100000) if n % 100000 else '')
    return _to_words(n // 10000000) + ' Crore' + (' ' + _to_words(n % 10000000) if n % 10000000 else '')


def amount_in_words(amount) -> str:
    val = float(amount or 0)
    if val <= 0:
        return 'Rs. Zero Only'
    int_part = int(math.floor(val))
    dec_part = round((val - int_part) * 100)
    words = _to_words(int_part) or 'Zero'
    if dec_part > 0:
        words += ' and ' + _to_words(dec_part) + ' Paise'
    return f'Rs. {words} Only'


def fmt_amt(value) -> str:
    """Format number in Indian grouping (1,00,000.00)."""
    val = float(value or 0)
    neg = val < 0
    val = abs(val)
    s = f'{val:.2f}'
    whole, dec = s.split('.')
    if len(whole) > 3:
        last3 = whole[-3:]
        rest = whole[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        whole = ','.join(reversed(groups)) + ',' + last3
    return f'{"-" if neg else ""}{whole}.{dec}'


def fmt_expiry(date_val) -> str:
    if not date_val:
        return '—'
    if hasattr(date_val, 'strftime'):
        return date_val.strftime('%m/%y')
    s = str(date_val)
    try:
        from datetime import datetime
        dt = datetime.fromisoformat(s[:10])
        return dt.strftime('%m/%y')
    except Exception:
        return s


def to_paise(val) -> float:
    return round(float(val or 0), 2)


A4_RETAIL_COLUMNS = [
    {'id': 'sn', 'label': 'SN', 'isVisible': True, 'order': 1, 'width': '5%'},
    {'id': 'productName', 'label': 'Item Name & Company', 'isVisible': True, 'order': 2, 'width': '31%'},
    {'id': 'batch', 'label': 'Batch', 'isVisible': True, 'order': 3, 'width': '11%'},
    {'id': 'exp', 'label': 'Exp', 'isVisible': True, 'order': 4, 'width': '8%'},
    {'id': 'qty', 'label': 'Qty', 'isVisible': True, 'order': 5, 'width': '8%'},
    {'id': 'mrp', 'label': 'MRP', 'isVisible': True, 'order': 6, 'width': '9%'},
    {'id': 'ptr', 'label': 'Rate', 'isVisible': True, 'order': 7, 'width': '9%'},
    {'id': 'disc', 'label': 'Disc', 'isVisible': True, 'order': 8, 'width': '7%'},
    {'id': 'amount', 'label': 'Amount(₹)', 'isVisible': True, 'order': 9, 'width': '12%'},
]

A4_WHOLESALE_COLUMNS = [
    {'id': 'sn', 'label': 'SN', 'isVisible': True, 'order': 1, 'width': '4%'},
    {'id': 'productName', 'label': 'Item Name & Details', 'isVisible': True, 'order': 2, 'width': '22%'},
    {'id': 'hsn', 'label': 'HSN', 'isVisible': True, 'order': 3, 'width': '6%'},
    {'id': 'batch', 'label': 'Batch', 'isVisible': True, 'order': 4, 'width': '8%'},
    {'id': 'exp', 'label': 'Exp', 'isVisible': True, 'order': 5, 'width': '6%'},
    {'id': 'b_qty', 'label': 'B-Qty', 'isVisible': True, 'order': 6, 'width': '5%'},
    {'id': 'f_qty', 'label': 'F-Qty', 'isVisible': True, 'order': 7, 'width': '5%'},
    {'id': 'mrp', 'label': 'MRP', 'isVisible': True, 'order': 8, 'width': '7%'},
    {'id': 'ptr', 'label': 'Rate', 'isVisible': True, 'order': 9, 'width': '7%'},
    {'id': 'disc', 'label': 'Disc', 'isVisible': True, 'order': 10, 'width': '5%'},
    {'id': 'gst', 'label': 'GST', 'isVisible': True, 'order': 11, 'width': '5%'},
    {'id': 'taxable', 'label': 'Taxable', 'isVisible': True, 'order': 12, 'width': '8%'},
    {'id': 'amount', 'label': 'Amount(₹)', 'isVisible': True, 'order': 13, 'width': '12%'},
]


def _parse_pct_width(w) -> float:
    try:
        return float(str(w or '0').replace('%', '').strip())
    except Exception:
        return 0.0


def resolve_a4_columns(saved_columns, is_wholesale: bool):
    def shown(cols):
        return sorted([c for c in (cols or []) if c.get('isVisible', True)], key=lambda c: c.get('order', 99))

    columns = shown(saved_columns)
    if not columns or any(_parse_pct_width(c.get('width')) <= 0 for c in columns):
        columns = shown(A4_WHOLESALE_COLUMNS if is_wholesale else A4_RETAIL_COLUMNS)

    total = sum(_parse_pct_width(c.get('width')) for c in columns) or 100.0
    result = []
    for c in columns:
        pct = (_parse_pct_width(c.get('width')) * 100.0) / total
        result.append({
            'id': c.get('id'),
            'label': c.get('label', ''),
            'width': f'{pct:.3f}%',
        })
    return result


def render_pdf_from_template(template_name: str, context: dict) -> bytes:
    from weasyprint import HTML
    html_str = render_to_string(template_name, context)
    return HTML(string=html_str).write_pdf()


def qr_data_uri(payload: str) -> str:
    """Return a crisp SVG data URI for a QR code payload, or '' if unavailable."""
    text = (payload or '').strip()
    if not text:
        return ''
    try:
        import segno
        return segno.make(text, error='m').svg_data_uri(scale=3, border=1, dark='#111827')
    except Exception:
        return ''
