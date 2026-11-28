"""The HSN code of a billed line: what was saved on it, else its product's (older lines never had one saved)."""


def line_hsn(item, default='3004') -> str:
    saved = (item.hsn_code or '').strip()
    if saved:
        return saved
    product = getattr(item.batch, 'product', None) if item.batch_id else None
    return (getattr(product, 'hsn_code', '') or '').strip() or default
