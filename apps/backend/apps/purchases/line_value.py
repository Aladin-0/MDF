"""
What a saved purchase line is worth, in one place: the GST returns and purchase returns both read it.
"""
from decimal import Decimal

ZERO = Decimal('0')
CENT = Decimal('0.01')


def taxable_by_line(invoice, items) -> dict:
    """
    {line id: taxable value after the bill discount}. A bill discount lowers the taxable value, but older lines were
    saved with their value BEFORE it (and their GST after it); those are scaled to the bill's own taxable figure.
    """
    listed = sum((i.taxable_amount or ZERO for i in items), ZERO)
    header = invoice.taxable_amount or ZERO
    discounted = (invoice.invoice_discount or ZERO) > 0 and ZERO < header < listed - CENT
    return {i.id: ((i.taxable_amount or ZERO) * header / listed).quantize(CENT) if discounted else (i.taxable_amount or ZERO)
            for i in items}


def return_rates(invoice, items) -> dict:
    """
    {line id: pre-tax rate per paid pack} offered on a purchase return: the line's taxable value after discounts, with
    bill-level adjustments (freight, ledger adjustment, round-off) spread over the lines.
    """
    taxable = taxable_by_line(invoice, items)
    listed = sum((taxable[i.id] + (i.gst_amount or ZERO) + (i.cess_amount or ZERO) for i in items), ZERO)
    ratio = (invoice.grand_total or ZERO) / listed if listed > 0 else Decimal('1')
    return {i.id: (taxable[i.id] * ratio / i.qty).quantize(CENT) if i.qty > 0 else ZERO for i in items}
