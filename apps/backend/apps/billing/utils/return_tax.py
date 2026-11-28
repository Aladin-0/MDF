"""
What a sales return (credit note) is worth, and how much of that is tax. ONE rule, used by the books
(`journal_service.post_sales_return`) and the GST returns (`reports/gst_snapshot_service.py`).

The credit note is the amount actually given back (the goods' value less any deduction),
shared over the lines by their value, each at the rate and tax type of the line it returns. `return_rate` is a
tax-INCLUSIVE price per pack, so the tax is taken out of the value, never added on top of it.
"""
from decimal import Decimal

from apps.billing.utils.item_amounts import split_tax
from apps.core.gst_state import bill_is_interstate

CENT = Decimal('0.01')
ZERO = Decimal('0')


class ReturnValueError(ValueError):
    pass


def sold_units(sale_item, pack_size) -> int:
    return (sale_item.qty_strips * (pack_size or 1)) + (sale_item.qty_loose or 0)


def check_return_value(sale_item, pack_size, units, value):
    """
    Refuse a return line worth more than those units were billed for (the rate comes from the client: any figure was
    accepted and refunded). Allows the paise lost when the screen rounds a per-pack rate.
    """
    sold = sold_units(sale_item, pack_size)
    billed = sale_item.total_amount or ZERO
    if sold <= 0 or billed <= 0:
        return
    share = (billed * Decimal(units) / Decimal(sold)).quantize(CENT)
    packs = Decimal(units) / Decimal(pack_size or 1)
    if value > share + Decimal('0.50') + packs * Decimal('0.01'):
        raise ReturnValueError(
            f"{sale_item.product_name}: the return value ₹{value} is more than the ₹{share} billed for those units.")


def return_tax_lines(sales_return) -> list:
    """One dict per return line: item, rate, value, taxable, cgst, sgst, igst."""
    items = list(sales_return.items.select_related('original_sale_item', 'batch__product').all())
    gross = sum((i.total_amount or ZERO for i in items), ZERO)
    # goods less deduction, which is what `total_amount` holds on returns made here; taken from the lines so that an
    # imported return (whose header is what was paid out, possibly rounded or not found) still carries its goods
    net = max(ZERO, gross - (sales_return.deduction_amount or ZERO))
    if not items or gross <= 0 or net <= 0:
        return []

    original = sales_return.original_sale
    interstate = bill_is_interstate(original) if original is not None else False

    lines, given = [], ZERO
    for index, item in enumerate(items):
        if index == len(items) - 1:
            value = net - given                      # the last line takes the paise left over
        else:
            value = ((item.total_amount or ZERO) * net / gross).quantize(CENT)
            given += value
        source = item.original_sale_item
        if source is not None:
            rate = source.gst_rate or ZERO
        else:
            product = getattr(item.batch, 'product', None) if item.batch_id else None
            rate = (getattr(product, 'gst_rate', None) or ZERO)
        taxable = (value * 100 / (100 + rate)).quantize(CENT)
        cgst, sgst, igst = split_tax(value - taxable, interstate)
        lines.append({'item': item, 'rate': rate, 'value': value, 'taxable': taxable,
                      'cgst': cgst, 'sgst': sgst, 'igst': igst})
    return lines
