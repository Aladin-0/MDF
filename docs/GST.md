# GST: the rules

Read this before changing how tax is billed, booked or reported.

## Inter-state or intra-state: one rule

`apps/core/gst_state.py` (screen copy: `apps/frontend/lib/gstState.ts`, keep the two in step).

A customer's record is read before their ledger (as the billing screen does); a supplier's **ledger** before the
supplier record (as the purchase screen does).

1. The party's GSTIN.
2. Their state name, mapped to a GST state code.
3. A name that cannot be mapped is compared with the outlet's state name.
4. Nothing known: intra-state.

The shop's own state is `Outlet.state`, then its GSTIN. `Customer.state_code` is never read (it defaults to `27`).

**A sale decides once.** The bill stores `is_interstate`, `place_of_supply` (2-digit code) and the CGST/SGST/IGST
amounts on the header and on every line. The journal, the GST reports, returns and prints read what the bill stored.
An edit keeps the bill's tax type unless the customer changes. Do not compare state names anywhere else.

`SaleInvoice.cgst / sgst / igst` are **rates** (percent). Money is `cgst_amount / sgst_amount / igst_amount`.

Purchases store no split, so the purchase journal, debit-note journal and snapshot each call `decide_supply`.

## What a document is worth

| What | Rule |
|---|---|
| Sale line split | `billing/utils/item_amounts.split_tax`: CGST rounded down, SGST the rest |
| Sales return (credit note) | `billing/utils/return_tax.py`: the amount given back (goods less deduction), GST taken out of it at the original line's rate; a line may not exceed what was billed for those units |
| Purchase line taxable | `purchases/line_value.taxable_by_line`: after the bill discount |
| Purchase return rate | `purchases/line_value.return_rates` (create and edit) |
| HSN of a billed line | saved on the line at billing; older lines fall back to the product (`billing/utils/hsn.line_hsn`) |

No code refuses a GST rate for not being a "current slab" (`test_gst_rate_never_blocks.py`).

## GSTR-1 / GSTR-3B / 2B reconciliation

All are built from `GSTTransactionSnapshot` rows (`reports/gst_snapshot_service.py`).

- `ensure_gst_snapshots(outlet, start, end)` adds the row of every finished document that has none: sales (not
  cancelled), sales returns, POSTED purchases with a date and supplier, debit notes. **Every report calls it before
  reading.** A new report must too.
- `reports/signals.py` drops a document's row when it is saved or deleted; the next report rebuilds it. A
  `queryset.update()` that changes GST figures bypasses this: save the object instead.
- Rows of documents nobody has touched are left as they are. To recalculate them:

```
python manage.py rebuild_gst_snapshots --from 2026-10-01 --to 2026-10-31            # shows the differences only
python manage.py rebuild_gst_snapshots --from 2026-10-01 --to 2026-10-31 --apply    # writes them
```

`--apply` changes the figures of those months. Compare with the returns already filed first. Never run it from a
migration.

- Documents are built 200 at a time. A document with figures but no item lines is counted from its header; a debit
  note whose lines carry no rate shares its own GST figure over them. A purchase without a supplier GSTIN takes its
  tax type from the books (IGST ledger or not), then the supplier's state.
- A document that cannot be turned into a row is logged, shown as a blocking error on the summary, and makes every
  download answer 422 with its number: a return is never handed out with gaps (`incomplete_notice`).
- Migration `reports.0011` indexes the snapshot's document id (every bill save deletes by it).
- After a deploy, run `python manage.py sync_missing_snapshots` once, so that the first person to open the GST pages
  does not wait while months of imported documents are built.
- Saving a purchase drops its row, so an earlier 2B reconciliation run loses that line: run it again.
- A cancelled bill cannot be returned.

- 0% goods are nil-rated / exempt (3.1(c)); "zero rated" (3.1(b)) means exports only.
- GSTR-3B workbook table 3.1: C taxable, D IGST, E CGST, F is the template's `=E` formula, G cess.
- `USE_TZ` is off: use `date.today()`, not `timezone.localdate()`.
- Downloads need `CanExportGST` (`export_reports` in `ACCESS_CONTROL.md`).

## Input tax credit needs a supplier GSTIN

`reports/itc.py`. A supplier with no GSTIN (neither on the supplier record nor on its ledger in that outlet; `URD` or a
blank is not one) gives no credit: their purchases, purchase returns, written-off-stock and Rule 37 reversals and
reclaims are left out of GSTR-3B table 4. Reverse-charge and import purchases are not affected.

It is decided **when a return is built**, never stored on the report row, so entering the GSTIN on the supplier (or its
ledger) brings the credit back, for past months too, without a rebuild. The summary shows what was left out as a
warning (`GST-ITC-NO-GSTIN`) that does not block. The same predicate (`supplier_has_gstin`) decides whether a purchase's
tax type comes from the GSTIN or from the books.

## Known limits (not yet decided or built)

- The purchase journal still books input GST in the accounts for a supplier with no GSTIN.
- `reports/gstr2b_service.py` (no screen calls it) would defer and later claim credit that GSTR-3B already counts in
  the purchase's own month: wiring it up needs that fixed first.
- An imported (Marg) sales return has no original bill: its tax is taken at the product's current rate, as intra-state.
- The Marg reload (`marg_import/parties.PURGE`) kept GST rows. Rows made before a reload can still describe deleted
  bills: only `rebuild_gst_snapshots --apply` removes them.
- Sale create and edit: a line total below rate x quantity is accepted down to the cost floor without counting against
  the staff discount cap; wholesale can come out above MRP once GST is added; odd paise always go to SGST.
- Changing only the customer in a header correction does not re-tax the bill.
- A bill with an IRN can still have its values edited; the e-way bill is not cancelled with it.
- `POST /accounts/credit-notes/` (no screen uses it) still reverses the whole sale. `sales/<id>/patch-ewb/`, a test
  endpoint, is still live for admins.
- The thermal slip's Subtotal / Discount / Taxable lines do not add up on every bill; ERP sales books have no 40%
  column; the old `/reports/gst/*` endpoints (no screen) ignore cancelled bills.
- Sandbox: test and live base URLs are mixed, the platform token is not refreshed, credentials are not per outlet, an
  outlet with no settings row is treated as e-invoice enabled, and the 2B sync does not accept a `cdnr` section.
- Outlet and ledger GSTINs are not validated.
- Purchase and debit-note tax figures are stored as the client sends them.
- Purchase-return rates still spread freight into the taxable value.
- Sale create accepts the client's GST rate even when it differs from the product's.
- HSN summary unit (UQC) is always `PAC`; the GSTR-1 `exemp` sheet is not filled; JSON dates are not in the portal's
  `dd-mm-yyyy` form (unverified against the offline tool).
- E-invoice / e-way bill payload figures and addresses are not verified against the NIC schema; the e-invoice and
  e-way settings toggles are saved in the browser only.
- The Sandbox provider still has a mock GSTR-2B fallback, and `/reports/gstr2a/` returns placeholder 2A rows.
