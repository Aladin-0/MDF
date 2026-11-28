from collections import defaultdict
from typing import Dict, Any, List
from decimal import Decimal

BUSINESS_DIRECTION_SIGN = {
    'sale': 1,
    'purchase': 1,
    'sales_return': -1,
    'purchase_return': -1,
    'sales_credit_note': -1,
    'sales_debit_note': 1,
    'purchase_credit_note': -1,
    'purchase_debit_note': 1,
}

def format_gst_date(dt_input):
    if not dt_input: return None
    from datetime import date, datetime
    if isinstance(dt_input, str):
        if len(dt_input) == 10 and dt_input[4] == '-':
            dt_input = datetime.strptime(dt_input, "%Y-%m-%d").date()
        elif len(dt_input) == 10 and dt_input[2] == '-':
            dt_input = datetime.strptime(dt_input, "%d-%m-%Y").date()
        else:
            from dateutil.parser import parse
            dt_input = parse(dt_input).date()
    months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
    return f"{dt_input.day:02d}-{months[dt_input.month - 1]}-{dt_input.year}"

from apps.reports.itc import rows_without_credit, unregistered_documents
from apps.reports.models import GSTTransactionSnapshot

class GSTR1Builder:
    """Builds the GSTR-1 payload from GST Transaction Snapshots."""
    def __init__(self, gstin: str, period: str = None, db: str = 'default', start_date: str = None, end_date: str = None):
        self.gstin = gstin
        self.period = period
        self.db = db

        if not self.period and start_date:
            try:
                from datetime import datetime
                dt = datetime.strptime(start_date, "%Y-%m-%d")
                self.period = dt.strftime("%m%Y")
            except ValueError:
                pass

        qs = GSTTransactionSnapshot.objects.using(self.db).filter(
            outlet__gstin=gstin,
            transaction_type__in=['sale', 'sales_return', 'sales_credit_note', 'sales_debit_note']
        )
        if period:
            qs = qs.filter(period=period)
        if start_date and end_date:
            qs = qs.filter(document_date__gte=start_date, document_date__lte=end_date)
        self.snapshots = qs
        
        from apps.core.models import Outlet
        import os
        outlet = Outlet.objects.using(self.db).filter(gstin=gstin).first()
        self.default_pos = outlet.state_code if outlet and outlet.state_code else os.environ.get('DEFAULT_POS', '27')

    def build_b2b(self) -> List[Dict]:
        """B2B Invoices (B2B)"""
        b2b_data = defaultdict(lambda: {"inv": []})
        
        for snap in self.snapshots:
            json_data = snap.snapshot_json
            if not json_data.get('is_b2b'):
                continue
                
            cust_gstin = json_data.get('customer_gstin')
            if not cust_gstin:
                continue

            if snap.transaction_type in ['sales_return', 'sales_credit_note', 'sales_debit_note']:
                continue
                
            items = []
            for rate, values in json_data.get('items_by_rate', {}).items():
                if float(values['taxable_amount']) > 0:
                    items.append({
                        "num": len(items) + 1,
                        "itm_det": {
                            "rt": float(rate),
                            "txval": float(values['taxable_amount']),
                            "iamt": float(values['igst']),
                            "camt": float(values['cgst']),
                            "samt": float(values['sgst']),
                            "csamt": float(values['cess'])
                        }
                    })
                    
            if items:
                # Calculate total invoice value (simplified)
                val = float(sum(Decimal(str(i["itm_det"]["txval"])) + Decimal(str(i["itm_det"]["iamt"])) + Decimal(str(i["itm_det"]["camt"])) + Decimal(str(i["itm_det"]["samt"])) + Decimal(str(i["itm_det"]["csamt"])) for i in items))
                b2b_data[cust_gstin]["inv"].append({
                    "inum": snap.document_number,
                    "idt": format_gst_date(snap.document_date),
                    "val": val,
                    "pos": cust_gstin[:2],
                    "rchrg": "N",
                    "inv_typ": "R",
                    "itms": items
                })

        return [{"ctin": k, "inv": v["inv"]} for k, v in b2b_data.items() if v["inv"]]

    def build_b2cs(self) -> List[Dict]:
        """B2C Small (B2CS)"""
        b2cs_agg = defaultdict(lambda: {
            "txval": Decimal('0.0'),
            "iamt": Decimal('0.0'),
            "camt": Decimal('0.0'),
            "samt": Decimal('0.0'),
            "csamt": Decimal('0.0')
        })
        
        for snap in self.snapshots:
            json_data = snap.snapshot_json
            if json_data.get('is_b2b'):
                continue
            
            # Exclude non-B2CS (e.g. B2CL) for both sales and returns
            if json_data.get('original_supply_classification', 'B2CS') != 'B2CS':
                continue
            
            # For unregistered, pos is from the snapshot (Place of Supply)
            pos = json_data.get('pos') or self.default_pos
            supplier_state = json_data.get('supplier_state_code') or self.default_pos
            sply_ty = "INTRA" if pos == supplier_state else "INTER"
            
            multiplier = Decimal(str(BUSINESS_DIRECTION_SIGN.get(snap.transaction_type, 1)))
            
            for rate, values in json_data.get('items_by_rate', {}).items():
                if float(values['taxable_amount']) > 0:
                    key = (pos, sply_ty, float(rate), "OE")
                    b2cs_agg[key]["txval"] += (Decimal(str(values['taxable_amount'])) * multiplier)
                    b2cs_agg[key]["iamt"] += (Decimal(str(values['igst'])) * multiplier)
                    b2cs_agg[key]["camt"] += (Decimal(str(values['cgst'])) * multiplier)
                    b2cs_agg[key]["samt"] += (Decimal(str(values['sgst'])) * multiplier)
                    b2cs_agg[key]["csamt"] += (Decimal(str(values['cess'])) * multiplier)
                    
        result = []
        sorted_b2cs_items = sorted(
            b2cs_agg.items(),
            key=lambda x: (
                Decimal(str(x[0][2])),  # rate
                str(x[0][0])            # pos
            )
        )
        for (pos, sply_ty, rate, typ), vals in sorted_b2cs_items:
            if vals["txval"] != Decimal('0.0'):
                result.append({
                    "sply_ty": sply_ty,
                    "rt": rate,
                    "typ": typ,
                    "pos": pos,
                    "txval": float(round(vals["txval"], 2)),
                    "iamt": float(round(vals["iamt"], 2)),
                    "camt": float(round(vals["camt"], 2)),
                    "samt": float(round(vals["samt"], 2)),
                    "csamt": float(round(vals["csamt"], 2))
                })
        return result

    def build_b2cl(self) -> List[Dict]:
        """B2C Large (B2CL)"""
        b2cl_data = defaultdict(lambda: {"inv": []})
        
        for snap in self.snapshots:
            json_data = snap.snapshot_json
            if json_data.get('is_b2b'):
                continue
            
            # Only B2CL
            if json_data.get('original_supply_classification', 'B2CS') != 'B2CL':
                continue
                
            if snap.transaction_type in ['sales_return', 'sales_credit_note', 'sales_debit_note']:
                continue # Returns are in CDNUR
                
            pos = json_data.get('pos') or self.default_pos
            
            items = []
            for rate, values in json_data.get('items_by_rate', {}).items():
                if float(values['taxable_amount']) > 0:
                    items.append({
                        "num": len(items) + 1,
                        "itm_det": {
                            "rt": float(rate),
                            "txval": float(values['taxable_amount']),
                            "iamt": float(values['igst']),
                            "csamt": float(values['cess'])
                        }
                    })
                    
            if items:
                val = float(sum(Decimal(str(i["itm_det"]["txval"])) + Decimal(str(i["itm_det"]["iamt"])) + Decimal(str(i["itm_det"]["csamt"])) for i in items))
                b2cl_data[pos]["inv"].append({
                    "inum": snap.document_number,
                    "idt": format_gst_date(snap.document_date),
                    "val": val,
                    "itms": items
                })

        return [{"pos": k, "inv": v["inv"]} for k, v in b2cl_data.items() if v["inv"]]

    def build_hsn(self) -> Dict[str, Any]:
        """HSN Summary"""
        def new_agg():
            return {
                "qty": Decimal('0.0'),
                "txval": Decimal('0.0'),
                "iamt": Decimal('0.0'),
                "camt": Decimal('0.0'),
                "samt": Decimal('0.0'),
                "csamt": Decimal('0.0')
            }
        
        b2b_agg = defaultdict(new_agg)
        b2c_agg = defaultdict(new_agg)
        combined_agg = defaultdict(new_agg)
        
        for snap in self.snapshots:
            json_data = snap.snapshot_json
            multiplier = Decimal(str(BUSINESS_DIRECTION_SIGN.get(snap.transaction_type, 1)))
            
            is_b2b = json_data.get('is_b2b')
            bucket = None
            
            # 1. Manual override takes precedence
            explicit_classification = json_data.get('hsn_recipient_classification')
            if explicit_classification in ['B2B', 'B2C']:
                bucket = explicit_classification
            else:
                if snap.transaction_type in ['sales_return', 'sales_credit_note', 'sales_debit_note']:
                    # Derive from original supply
                    orig_cls = json_data.get('original_supply_classification')
                    if orig_cls == 'B2B':
                        bucket = 'B2B'
                    elif orig_cls in ['B2CS', 'B2CL']:
                        bucket = 'B2C'
                else:
                    # Normal sale
                    if is_b2b is True:
                        bucket = 'B2B'
                    elif is_b2b is False:
                        bucket = 'B2C'
                        
            if not bucket:
                from django.core.exceptions import ValidationError
                raise ValidationError(f"Cannot derive HSN recipient bucket for snapshot {snap.id}")

            for summary_key, values in json_data.get('hsn_summary', {}).items():
                if float(values['taxable_amount']) > 0 or values.get('qty', 0) > 0:
                    # the dict key is "<hsn>_<rate>_<uqc>": it went into the return as the HSN code
                    hsn_code = values.get('hsn_code') or summary_key.split('_')[0]
                    if hsn_code == '00000000':
                        continue # Filter out dummy HSNs
                    txval = values['taxable_amount']
                    if 'rate' in values:
                        rate = round(float(values['rate']), 2)
                    else:
                        gst = values['igst'] + values['cgst'] + values['sgst']
                        rate = round((gst / txval) * 100, 2) if txval > 0 else 0
                    
                    uqc = values.get('uqc', 'PAC')
                    key = (hsn_code, uqc, float(rate))
                    
                    target_agg = b2b_agg if bucket == 'B2B' else b2c_agg
                    
                    for agg in [target_agg, combined_agg]:
                        agg[key]["qty"] += (Decimal(str(values.get('qty', 0))) * multiplier)
                        if "desc" in values: agg[key]["desc"] = values["desc"]
                        agg[key]["txval"] += (Decimal(str(txval)) * multiplier)
                        agg[key]["iamt"] += (Decimal(str(values['igst'])) * multiplier)
                        agg[key]["camt"] += (Decimal(str(values['cgst'])) * multiplier)
                        agg[key]["samt"] += (Decimal(str(values['sgst'])) * multiplier)
                        agg[key]["csamt"] += (Decimal(str(values.get('cess', 0))) * multiplier)
                    
        def format_result(agg_dict):
            res = []
            sorted_items = sorted(
                agg_dict.items(),
                key=lambda x: (
                    Decimal(str(x[0][2])),  # rate
                    str(x[0][0])            # hsn_code
                )
            )
            for num, ((hsn, uqc, rate), vals) in enumerate(sorted_items, 1):
                if vals["txval"] != Decimal('0.0') or vals["qty"] != Decimal('0.0'):
                    val = vals["txval"] + vals["iamt"] + vals["camt"] + vals["samt"] + vals["csamt"]
                    res.append({
                        "num": num,
                        "hsn_sc": hsn,
                        "desc": vals.get("desc", ""),
                        "uqc": uqc,
                        "qty": float(round(vals["qty"], 2)),
                        "val": float(round(val, 2)),
                        "txval": float(round(vals["txval"], 2)),
                        "rt": rate,
                        "iamt": float(round(vals["iamt"], 2)),
                        "camt": float(round(vals["camt"], 2)),
                        "samt": float(round(vals["samt"], 2)),
                        "csamt": float(round(vals["csamt"], 2))
                    })
            return res
            
        return {
            "data": format_result(combined_agg),
            "b2b": {"data": format_result(b2b_agg)},
            "b2c": {"data": format_result(b2c_agg)}
        }
        
    def build_cdnr(self) -> List[Dict]:
        """Credit/Debit Notes Registered (CDNR)"""
        cdnr_data = defaultdict(lambda: {"nt": []})
        for snap in self.snapshots:
            json_data = snap.snapshot_json
            if snap.transaction_type not in ['sales_return', 'sales_credit_note', 'sales_debit_note'] or not json_data.get('is_b2b'):
                continue
            
            cust_gstin = json_data.get('customer_gstin')
            if not cust_gstin: continue

            items = []
            for rate, values in json_data.get('items_by_rate', {}).items():
                if float(values['taxable_amount']) > 0:
                    items.append({
                        "num": len(items) + 1,
                        "itm_det": {
                            "rt": float(rate),
                            "txval": float(values['taxable_amount']),
                            "iamt": float(values['igst']),
                            "camt": float(values['cgst']),
                            "samt": float(values['sgst']),
                            "csamt": float(values['cess'])
                        }
                    })
            if items:
                val = float(sum(Decimal(str(i["itm_det"]["txval"])) + Decimal(str(i["itm_det"]["iamt"])) + Decimal(str(i["itm_det"]["camt"])) + Decimal(str(i["itm_det"]["samt"])) + Decimal(str(i["itm_det"]["csamt"])) for i in items))
                cdnr_data[cust_gstin]["nt"].append({
                    "nt_num": json_data.get("note_number", snap.document_number),
                    "nt_dt": format_gst_date(json_data.get("note_date") or snap.document_date),
                    "ntty": "D" if snap.transaction_type == "sales_debit_note" else "C",
                    "p_gst": "N",
                    "rsn": json_data.get("reason", "Sales Return"),
                    "val": val,
                    "itms": items
                })
        return [{"ctin": k, "nt": v["nt"]} for k, v in cdnr_data.items() if v["nt"]]

    def build_cdnur(self) -> List[Dict]:
        """Credit/Debit Notes Unregistered (CDNUR)"""
        cdnur_list = []
        for snap in self.snapshots:
            json_data = snap.snapshot_json
            if snap.transaction_type not in ['sales_return', 'sales_credit_note', 'sales_debit_note'] or json_data.get('is_b2b'):
                continue
                
            note_typ = json_data.get("original_supply_classification", "B2CS")
            if note_typ == "B2CS":
                continue # Exclude B2CS returns from CDNUR
                
            items = []
            for rate, values in json_data.get('items_by_rate', {}).items():
                if float(values['taxable_amount']) > 0:
                    items.append({
                        "num": len(items) + 1,
                        "itm_det": {
                            "rt": float(rate),
                            "txval": float(values['taxable_amount']),
                            "iamt": float(values['igst']),
                            "camt": float(values['cgst']),
                            "samt": float(values['sgst']),
                            "csamt": float(values['cess'])
                        }
                    })
            if items:
                val = float(sum(Decimal(str(i["itm_det"]["txval"])) + Decimal(str(i["itm_det"]["iamt"])) + Decimal(str(i["itm_det"]["camt"])) + Decimal(str(i["itm_det"]["samt"])) + Decimal(str(i["itm_det"]["csamt"])) for i in items))
                cdnur_list.append({
                    "typ": note_typ,
                    "nt_num": json_data.get("note_number", snap.document_number),
                    "nt_dt": format_gst_date(json_data.get("note_date") or snap.document_date),
                    "ntty": "C",
                    "p_gst": "N",
                    "rsn": json_data.get("reason", "Sales Return"),
                    "val": val,
                    "itms": items
                })
        return cdnur_list

    def generate_json(self) -> Dict[str, Any]:
        from apps.reports.validators import GSTR1Validator
        
        validator = GSTR1Validator()
        validation_result = validator.validate_snapshots(self.snapshots)
        
        payload = {
            "gstin": self.gstin,
            "fp": self.period,
            "gt": 0.0,
            "cur_gt": 0.0,
            "b2b": self.build_b2b(),
            "b2cl": self.build_b2cl(),
            "b2cs": self.build_b2cs(),
            "cdnr": self.build_cdnr(),
            "cdnur": self.build_cdnur(),
            "hsn": self.build_hsn()
        }
        
        json_validation = validator.validate_json(payload)
        validation_result.issues.extend(json_validation.issues)
        
        payload["_metadata"] = {
            "validation_warnings": [w.__dict__ for w in validation_result.warnings],
            "blocking_errors": [e.__dict__ for e in validation_result.blocking_errors],
            "info": [i.__dict__ for i in validation_result.info],
            "is_valid_for_export": not validation_result.has_blocking_errors()
        }
        return payload

class GSTR3BBuilder:
    """
    Builds the GSTR-3B payload structure strictly based on GST rules
    for ITC, Output tax, Reverse Charge, and Exemptions.
    """
    def __init__(self, gstin: str, period: str = None, db: str = 'default', start_date: str = None, end_date: str = None):
        self.gstin = gstin
        self.period = period
        self.db = db

        if not self.period and start_date:
            try:
                from datetime import datetime
                dt = datetime.strptime(start_date, "%Y-%m-%d")
                self.period = dt.strftime("%m%Y")
            except ValueError:
                pass

        qs = GSTTransactionSnapshot.objects.using(self.db).filter(
            outlet__gstin=gstin
        )
        if period:
            qs = qs.filter(period=period)
        if start_date and end_date:
            qs = qs.filter(document_date__gte=start_date, document_date__lte=end_date)
        self.snapshots = qs

    def generate_json(self) -> Dict[str, Any]:
        from decimal import Decimal
        
        def new_tax_dict():
            return {"txval": Decimal('0.00'), "iamt": Decimal('0.00'), "camt": Decimal('0.00'), "samt": Decimal('0.00'), "csamt": Decimal('0.00')}

        # Table 3.1
        t31 = {
            "osup_det": new_tax_dict(),
            "osup_zero": {"txval": Decimal('0.00'), "iamt": Decimal('0.00'), "csamt": Decimal('0.00')},
            "osup_nil_exmp": {"txval": Decimal('0.00'), "iamt": Decimal('0.00'), "camt": Decimal('0.00'), "samt": Decimal('0.00')},
            "isup_rev": new_tax_dict(),
            "osup_nongst": new_tax_dict()
        }

        # Table 3.2
        t32_unreg = defaultdict(lambda: {"txval": Decimal('0.00'), "iamt": Decimal('0.00')})

        # Table 4 (ITC Available)
        itc_import_goods = {"iamt": Decimal('0.00'), "csamt": Decimal('0.00')}
        itc_import_services = {"iamt": Decimal('0.00'), "csamt": Decimal('0.00')}
        itc_rcm = {"iamt": Decimal('0.00'), "camt": Decimal('0.00'), "samt": Decimal('0.00'), "csamt": Decimal('0.00')}
        itc_isd = {"iamt": Decimal('0.00'), "camt": Decimal('0.00'), "samt": Decimal('0.00'), "csamt": Decimal('0.00')}
        itc_all_other = {"iamt": Decimal('0.00'), "camt": Decimal('0.00'), "samt": Decimal('0.00'), "csamt": Decimal('0.00')}

        # First, iterate over ALL snapshots for Outward Supplies (Table 3) and RCM Inward liability (3.1.d)
        for snap in self.snapshots:
            json_data = snap.snapshot_json
            is_inward = snap.transaction_type in ['purchase', 'purchase_return', 'purchase_credit_note', 'purchase_debit_note']
            
            # Treat returns as negative amounts
            multiplier = Decimal(str(BUSINESS_DIRECTION_SIGN.get(snap.transaction_type, 1)))

            is_rcm = json_data.get('is_rcm', False)
            is_exempt = json_data.get('is_exempt', False)
            is_b2b = json_data.get('is_b2b', False)
            is_interstate = json_data.get('is_interstate', False)
            pos = json_data.get('pos', '')

            for rate, values in json_data.get('items_by_rate', {}).items():
                tx = Decimal(str(values['taxable_amount'])) * multiplier
                ig = Decimal(str(values['igst'])) * multiplier
                cg = Decimal(str(values['cgst'])) * multiplier
                sg = Decimal(str(values['sgst'])) * multiplier
                cs = Decimal(str(values['cess'])) * multiplier

                # 0% goods are nil-rated / exempt (3.1(c)). 3.1(b) "zero rated" is exports and SEZ supplies only, and
                # rates are stored as "0.00", which the old text comparison did not match at all.
                is_zero_rated = bool(json_data.get('is_zero_rated'))
                is_nil_rated = Decimal(str(rate)) == 0 and not is_zero_rated

                if is_inward:
                    # Inward supplies - ONLY liability side (3.1d) here
                    if is_rcm:
                        t31["isup_rev"]["txval"] += tx
                        t31["isup_rev"]["iamt"] += ig
                        t31["isup_rev"]["camt"] += cg
                        t31["isup_rev"]["samt"] += sg
                        t31["isup_rev"]["csamt"] += cs
                else:
                    # Outward supplies
                    if is_zero_rated:
                        t31["osup_zero"]["txval"] += tx
                        t31["osup_zero"]["iamt"] += ig
                        t31["osup_zero"]["csamt"] += cs
                    elif is_exempt or is_nil_rated:
                        t31["osup_nil_exmp"]["txval"] += tx
                        t31["osup_nil_exmp"]["iamt"] += ig
                        t31["osup_nil_exmp"]["camt"] += cg
                        t31["osup_nil_exmp"]["samt"] += sg
                    else:
                        t31["osup_det"]["txval"] += tx
                        t31["osup_det"]["iamt"] += ig
                        t31["osup_det"]["camt"] += cg
                        t31["osup_det"]["samt"] += sg
                        t31["osup_det"]["csamt"] += cs
                        if is_interstate and not is_b2b and pos:
                            t32_unreg[pos]["txval"] += tx
                            t32_unreg[pos]["iamt"] += ig

        # Second, iterate over PURCHASE records for Table 4(A) ITC Available
        # Since Sandbox GSTR-2B may not be synced/reconciled, we use seeded purchase snapshots.
        purchases = list(self.snapshots.filter(
            transaction_type__in=['purchase', 'purchase_return', 'purchase_credit_note', 'purchase_debit_note']
        ))
        # a supplier with no GSTIN gives no credit (apps/reports/itc.py); what is left out is kept for the screen
        without_credit = rows_without_credit(purchases, self.db)
        self.itc_left_out = {'documents': 0, 'gst': Decimal('0.00'), 'suppliers': set()}
        
        for snap in purchases:
            json_data = snap.snapshot_json
            multiplier = Decimal(str(BUSINESS_DIRECTION_SIGN.get(snap.transaction_type, 1)))
            is_import = json_data.get('is_import', False)
            is_rcm = json_data.get('is_rcm', False)

            if snap.pk in without_credit:
                gst = sum((Decimal(str(v.get(k, 0))) for v in json_data.get('items_by_rate', {}).values()
                           for k in ('igst', 'cgst', 'sgst', 'cess')), Decimal('0.00'))
                self.itc_left_out['documents'] += 1
                self.itc_left_out['gst'] += gst * multiplier
                self.itc_left_out['suppliers'].add(without_credit[snap.pk])
                continue

            for rate, values in json_data.get('items_by_rate', {}).items():
                ig = Decimal(str(values['igst'])) * multiplier
                cg = Decimal(str(values['cgst'])) * multiplier
                sg = Decimal(str(values['sgst'])) * multiplier
                cs = Decimal(str(values['cess'])) * multiplier

                if is_rcm:
                    itc_rcm["iamt"] += ig
                    itc_rcm["camt"] += cg
                    itc_rcm["samt"] += sg
                    itc_rcm["csamt"] += cs
                elif is_import:
                    itc_import_goods["iamt"] += ig
                    itc_import_goods["csamt"] += cs
                else:
                    itc_all_other["iamt"] += ig
                    itc_all_other["camt"] += cg
                    itc_all_other["samt"] += sg
                    itc_all_other["csamt"] += cs

        # Third, include claimed Deferred ITC from previous periods
        from apps.reports.models import DeferredITCEntry
        claimed_deferred = DeferredITCEntry.objects.using(self.db).filter(
            purchase_invoice__outlet__gstin=self.gstin,
            claimed_period=self.period, 
            status='CLAIMED'
        )
        from apps.purchases.models import PurchaseInvoice
        no_credit = unregistered_documents(PurchaseInvoice, [d.purchase_invoice_id for d in claimed_deferred], self.db)
        for d in claimed_deferred:
            if d.purchase_invoice_id in no_credit:
                continue
            itc_all_other["iamt"] += Decimal(str(d.iamt))
            itc_all_other["camt"] += Decimal(str(d.camt))
            itc_all_other["samt"] += Decimal(str(d.samt))
            itc_all_other["csamt"] += Decimal(str(d.csamt))

        # ITC Reversals from StockAdjustments (4B)
        from apps.inventory.models import StockAdjustment
        from apps.purchases.models import Rule37Adjustment
        from django.db.models import Sum, DecimalField
        from django.db.models.functions import Coalesce

        rev_17_5 = {"iamt": Decimal('0.00'), "camt": Decimal('0.00'), "samt": Decimal('0.00'), "csamt": Decimal('0.00')}
        rev_others = {"iamt": Decimal('0.00'), "camt": Decimal('0.00'), "samt": Decimal('0.00'), "csamt": Decimal('0.00')}
        itc_reclaimed = {"iamt": Decimal('0.00'), "camt": Decimal('0.00'), "samt": Decimal('0.00'), "csamt": Decimal('0.00')}

        try:
            month = int(self.period[:2])
            year = int(self.period[2:])
            
            # Phase A1: Section 17(5)(h) Physical Inventory Loss -> 4B(1) Rule 42,43,17(5)
            adjustments = StockAdjustment.objects.using(self.db).filter(
                outlet__gstin=self.gstin,
                status='APPROVED',
                effective_date__month=month,
                effective_date__year=year,
                gstr_reason_code='SECTION_17_5_H'
            )
            for adj in adjustments:
                bought_on = adj.allocations.values_list('source_purchase_item__invoice_id', flat=True)
                never_claimed = unregistered_documents(PurchaseInvoice, bought_on, self.db)
                allocs = adj.allocations.exclude(source_purchase_item__invoice_id__in=list(never_claimed)).aggregate(
                    sum_igst=Coalesce(Sum('reversed_igst_amount'), Decimal('0.00'), output_field=DecimalField()),
                    sum_cgst=Coalesce(Sum('reversed_cgst_amount'), Decimal('0.00'), output_field=DecimalField()),
                    sum_sgst=Coalesce(Sum('reversed_sgst_amount'), Decimal('0.00'), output_field=DecimalField()),
                    sum_cess=Coalesce(Sum('reversed_cess_amount'), Decimal('0.00'), output_field=DecimalField())
                )
                rev_17_5["iamt"] += allocs['sum_igst']
                rev_17_5["camt"] += allocs['sum_cgst']
                rev_17_5["samt"] += allocs['sum_sgst']
                rev_17_5["csamt"] += allocs['sum_cess']
                
            # Phase A2: Rule 37 Reversals -> 4B(2) Others
            # Phase A2: Rule 37 Reversals -> 4B(2) Others
            rule37_reversals = Rule37Adjustment.objects.using(self.db).filter(
                invoice__outlet__gstin=self.gstin,
                status='APPROVED',
                action_type='REVERSAL_DUE',
                calculation_date__month=month,
                calculation_date__year=year
            )
            never_claimed = unregistered_documents(
                PurchaseInvoice, Rule37Adjustment.objects.using(self.db).filter(invoice__outlet__gstin=self.gstin)
                .values_list('invoice_id', flat=True), self.db)
            rule37_reversals = rule37_reversals.exclude(invoice_id__in=list(never_claimed))
            for adj in rule37_reversals:
                rev_others["iamt"] += Decimal(str(adj.reversed_igst))
                rev_others["camt"] += Decimal(str(adj.reversed_cgst))
                rev_others["samt"] += Decimal(str(adj.reversed_sgst))
                rev_others["csamt"] += Decimal(str(adj.reversed_cess))

            # Reclaims
            # Reclaims
            rule37_reclaims = Rule37Adjustment.objects.using(self.db).filter(
                invoice__outlet__gstin=self.gstin,
                status='APPROVED',
                reclaim_period=self.period
            )
            for adj in rule37_reclaims.exclude(invoice_id__in=list(never_claimed)):
                ig = Decimal(str(adj.reclaimed_igst or '0.00'))
                cg = Decimal(str(adj.reclaimed_cgst or '0.00'))
                sg = Decimal(str(adj.reclaimed_sgst or '0.00'))
                cs = Decimal(str(adj.reversed_cess or '0.00'))
                
                # Reavailment gets added back to 4A(5)
                itc_all_other["iamt"] += ig
                itc_all_other["camt"] += cg
                itc_all_other["samt"] += sg
                itc_all_other["csamt"] += cs

                # Track for Table 4(D)(1)
                itc_reclaimed["iamt"] += ig
                itc_reclaimed["camt"] += cg
                itc_reclaimed["samt"] += sg
                itc_reclaimed["csamt"] += cs
        except Exception:
            pass

        itc_avl_list = [
            {"ty": "Import of Goods", "iamt": itc_import_goods["iamt"], "camt": Decimal('0.00'), "samt": Decimal('0.00'), "csamt": itc_import_goods["csamt"]},
            {"ty": "Import of Services", "iamt": itc_import_services["iamt"], "camt": Decimal('0.00'), "samt": Decimal('0.00'), "csamt": itc_import_services["csamt"]},
            {"ty": "Inward supplies liable to reverse charge", **itc_rcm},
            {"ty": "Inward supplies from ISD", **itc_isd},
            {"ty": "All other ITC", **itc_all_other},
        ]
        
        itc_rev_list = [
            {"ty": "Rule 42,43,17(5)", **rev_17_5},
            {"ty": "Others", **rev_others},
        ]

        # Build 3.2
        unreg_details = [{"pos": pos, "txval": vals["txval"], "iamt": vals["iamt"]} for pos, vals in t32_unreg.items() if vals["txval"] != 0]

        other_details_list = [
            {"ty": "ITC reclaimed which was reversed under Table 4(B)(2) in earlier tax period", **itc_reclaimed}
        ]

        payload = {
            "gstin": self.gstin,
            "ret_period": self.period,
            "sup_details": t31,
            "inter_sup": {
                "unreg_details": unreg_details,
                "comp_details": [],
                "uin_details": []
            },
            "itc_elg": {
                "itc_avl": [a for a in itc_avl_list if any(v != Decimal('0.00') for k, v in a.items() if k != "ty")],
                "itc_rev": [r for r in itc_rev_list if any(v != Decimal('0.00') for k, v in r.items() if k != "ty")],
                "itc_inelg": []
            },
            "other_details": [o for o in other_details_list if any(v != Decimal('0.00') for k, v in o.items() if k != "ty")]
        }
        
        from apps.reports.validators import GSTR3BValidator
        validator = GSTR3BValidator()
        validation_result = validator.validate_json(payload)
        
        payload["_metadata"] = {
            "disclaimer": "Draft GSTR-3B generated based on snapshots.",
            "validation_warnings": [w if isinstance(w, dict) else w.__dict__ for w in validation_result.warnings],
            "blocking_errors": [e if isinstance(e, dict) else e.__dict__ for e in validation_result.blocking_errors],
            "info": [i if isinstance(i, dict) else i.__dict__ for i in validation_result.info],
            "is_valid_for_export": not validation_result.has_blocking_errors()
        }
        
        return payload
