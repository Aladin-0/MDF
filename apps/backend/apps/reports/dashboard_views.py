import json
from datetime import date, timedelta
from decimal import Decimal
from django.http import JsonResponse, HttpResponse
from rest_framework.views import APIView
from apps.core.permissions import CanAccessReports, CanExportGST
from apps.reports.gst_snapshot_service import (ensure_gst_snapshots, ensure_period_snapshots, incomplete_notice,
                                               source_documents)
from rest_framework.response import Response

from apps.core.models import Outlet
from apps.reports.models import (GSTTransactionSnapshot, ITCReconciliationRun, ITCReconciliationResult, DeferredITCEntry,
                                 MISMATCH_STATUSES)
from apps.reports.gstr_builders import GSTR1Builder, GSTR3BBuilder
from apps.reports.itc import left_out_notice
from apps.reports.gstr2b_service import GSTR2BService

def get_current_outlet(request):
    return getattr(request.user, 'outlet', None)

class GSTPeriodsView(APIView):
    permission_classes = [CanAccessReports]
    
    def get(self, request):
        outlet = get_current_outlet(request)
        if not outlet:
            return Response([])

        from django.core.cache import cache
        from django.db.models import Count, Max

        # The last two months are completed first, so the month being filed is judged on all its documents. Older
        # months are listed from their documents and completed when they are opened.
        today = date.today()       # USE_TZ is off: timestamps are naive IST (timezone.localdate() raises)
        previous = today.replace(day=1) - timedelta(days=1)
        ensure_gst_snapshots(outlet, previous.replace(day=1), today)

        # Unique periods from snapshots, each with a fingerprint of its data (how many rows, when last changed)
        fingerprints = {
            row['period']: (row['n'], row['last'])
            for row in GSTTransactionSnapshot.objects.filter(outlet=outlet).values('period').annotate(n=Count('id'), last=Max('updated_at'))
        }
        listed = set(fingerprints)
        date_fields = {'sale': 'invoice_date', 'sales_return': 'return_date', 'purchase': 'invoice_date', 'purchase_return': 'date'}
        for kind, documents, _build in source_documents(outlet):
            plain = documents.prefetch_related(None)
            # sales are stamped with a time: their month is the local one (`dates()` fails on a datetime column)
            months = plain.datetimes(date_fields[kind], 'month') if kind == 'sale' else plain.dates(date_fields[kind], 'month')
            listed |= {d.strftime('%m%Y') for d in months if d}
        periods = sorted(listed, key=lambda p: (p[2:], p[:2]), reverse=True)     # newest first (MMYYYY text is not)

        result = []
        for p in periods:
            # Check status (draft if any blocking errors). Building both returns is the expensive part and this list
            # used to build them for EVERY period ever on every visit. The answer is remembered per period while the
            # period's snapshots are unchanged (closed months: built once), for at most 5 minutes because GSTR-3B also
            # reads ITC deferrals and write-offs, which the fingerprint does not cover.
            if p not in fingerprints:
                result.append({"period": p, "status": "draft"})     # nothing built yet: not checked
                continue
            n, last = fingerprints[p]
            key = f"gst:period-status:v1:{outlet.id}:{outlet.gstin}:{p}:{n}:{last.isoformat() if last else ''}"
            status = None
            try:
                status = cache.get(key)
            except Exception:
                pass
            if status is None:
                b1 = GSTR1Builder(outlet.gstin, p)
                p1 = b1.generate_json()
                b3 = GSTR3BBuilder(outlet.gstin, p)
                p3 = b3.generate_json()

                b1_blocking = p1.get('_metadata', {}).get('blocking_errors', [])
                b3_blocking = p3.get('_metadata', {}).get('blocking_errors', [])

                status = 'draft' if b1_blocking or b3_blocking else 'validated'
                try:
                    cache.set(key, status, 300)
                except Exception:
                    pass
            result.append({"period": p, "status": status})

        return Response(result)

class GSTSummaryView(APIView):
    permission_classes = [CanAccessReports]

    def get(self, request):
        outlet = get_current_outlet(request)
        if not outlet:
            return Response({"error": "No outlet found"}, status=404)
            
        start = request.query_params.get('start_date') or request.query_params.get('start') or request.query_params.get('from')
        end = request.query_params.get('end_date') or request.query_params.get('end') or request.query_params.get('to')
        return_type = request.query_params.get('return_type')

        # every finished document of the dates has its GST row before the totals are read
        notice = incomplete_notice(ensure_gst_snapshots(outlet, start, end))

        # GSTR-1
        b1 = GSTR1Builder(outlet.gstin, period=None, start_date=start, end_date=end)
        payload1 = b1.generate_json()
        
        b2b_total = sum(i.get('itm_det', {}).get('txval', 0) for b in payload1.get('b2b', []) for inv in b.get('inv', []) for i in inv.get('itms', []))
        b2cs_total = sum(b.get('txval', 0) for b in payload1.get('b2cs', []))
        b2cl_total = sum(i.get('itm_det', {}).get('txval', 0) for b in payload1.get('b2cl', []) for inv in b.get('inv', []) for i in inv.get('itms', []))
        cdnr_total = sum(i.get('itm_det', {}).get('txval', 0) for b in payload1.get('cdnr', []) for nt in b.get('nt', []) for i in nt.get('itms', []))
        cdnur_total = sum(i.get('itm_det', {}).get('txval', 0) for b in payload1.get('cdnur', []) for i in b.get('itms', []))
        hsn_count = len(payload1.get('hsn', {}).get('data', []))
        
        # GSTR-3B
        b3 = GSTR3BBuilder(outlet.gstin, period=None, start_date=start, end_date=end)
        payload3 = b3.generate_json()
        
        sup = payload3.get('sup_details', {})
        osup_det = sup.get('osup_det', {})
        outward_tax = {
            'igst': osup_det.get('iamt', 0),
            'cgst': osup_det.get('camt', 0),
            'sgst': osup_det.get('samt', 0),
            'total': osup_det.get('iamt', 0) + osup_det.get('camt', 0) + osup_det.get('samt', 0)
        }
        
        # net ITC = available (table 4A) less reversed (4B). It was read from a key the builder never writes: always 0.
        itc = payload3.get('itc_elg', {})

        def net(key):
            return (sum(row.get(key, 0) for row in itc.get('itc_avl', []))
                    - sum(row.get(key, 0) for row in itc.get('itc_rev', [])))

        net_itc = {'igst': net('iamt'), 'cgst': net('camt'), 'sgst': net('samt')}
        net_itc['total'] = net_itc['igst'] + net_itc['cgst'] + net_itc['sgst']
        
        cash_payable = {
            'igst': max(0, outward_tax['igst'] - net_itc['igst']),
            'cgst': max(0, outward_tax['cgst'] - net_itc['cgst']),
            'sgst': max(0, outward_tax['sgst'] - net_itc['sgst']),
        }
        cash_payable['total'] = cash_payable['igst'] + cash_payable['cgst'] + cash_payable['sgst']

        m1 = payload1.get('_metadata', {})
        m3 = payload3.get('_metadata', {})

        def normalize_validation_items(items):
            normalized = []
            for item in items:
                if isinstance(item, str):
                    normalized.append({"code": "INFO", "message": item})
                elif isinstance(item, dict):
                    msg = item.get('message') or item.get('warning') or item.get('issue') or item.get('error') or str(item)
                    code = item.get('code') or item.get('error_code') or "WARN"
                    ref = item.get('reference_id') or item.get('invoice_no')
                    d = {"code": str(code), "message": str(msg)}
                    if ref:
                        d["reference_id"] = str(ref)
                    normalized.append(d)
                else:
                    code = getattr(item, 'code', 'WARN')
                    msg = getattr(item, 'message', str(item))
                    normalized.append({"code": str(code), "message": str(msg)})
            return normalized

        m1_blocking = normalize_validation_items(m1.get('blocking_errors', []))
        m1_warnings = normalize_validation_items(m1.get('validation_warnings', []))
        m1_info = normalize_validation_items(m1.get('info', []))

        m3_blocking = normalize_validation_items(m3.get('blocking_errors', []))
        m3_warnings = normalize_validation_items(m3.get('validation_warnings', []))
        m3_info = normalize_validation_items(m3.get('info', []))

        if return_type == 'gstr1':
            blocking = m1_blocking
            warnings = m1_warnings
            info = m1_info
            is_valid = m1.get('is_valid_for_export', True)
        elif return_type == 'gstr3b':
            blocking = m3_blocking
            warnings = m3_warnings
            info = m3_info
            is_valid = m3.get('is_valid_for_export', True)
        else:
            # Combined / general overview
            gstr1_has_activity = (b2b_total > 0 or b2cs_total > 0 or b2cl_total > 0 or cdnr_total > 0)
            filtered_m3_warnings = [
                w for w in m3_warnings
                if not (gstr1_has_activity and 'Zero activity return' in w.get('message', ''))
            ]
            blocking = m1_blocking + m3_blocking
            warnings = m1_warnings + filtered_m3_warnings
            info = m1_info + m3_info
            is_valid = m1.get('is_valid_for_export', True) and m3.get('is_valid_for_export', True)

        if notice:
            blocking = blocking + [{"code": "GST-INCOMPLETE", "message": notice}]
            is_valid = False

        not_claimed = left_out_notice(getattr(b3, 'itc_left_out', None))
        if not_claimed and return_type != 'gstr1':
            warnings = warnings + [{"code": "GST-ITC-NO-GSTIN", "message": not_claimed}]       # does not block

        return Response({
            "gstr1": {
                "b2b_total": b2b_total,
                "b2cs_total": b2cs_total,
                "b2cl_total": b2cl_total,
                "cdnr_total": cdnr_total,
                "cdnur_total": cdnur_total,
                "hsn_count": hsn_count
            },
            "gstr3b": {
                "outward_tax": outward_tax,
                "net_itc": net_itc,
                "cash_payable": cash_payable,
                "sup_details": payload3.get('sup_details', {}),
                "itc_elg": payload3.get('itc_elg', {})
            },
            "validation": {
                "is_valid_for_export": is_valid,
                "blocking_errors": blocking,
                "warnings": warnings,
                "info": info
            },
            "mom_delta": {
                "outward_tax_change_pct": 0, # Mocked for MVP
                "net_itc_change_pct": 0
            }
        })

class GSTReconciliationView(APIView):
    permission_classes = [CanAccessReports]

    def get(self, request, fp):
        outlet = get_current_outlet(request)
        if not outlet:
            return Response({"error": "No outlet found"}, status=404)
            
        run = ITCReconciliationRun.objects.filter(outlet=outlet, period=fp).order_by('-run_date').first()
        if not run:
            return Response({
                "summary": {"matched_count": 0, "matched_tax_amount": 0, "missing_in_2b_count": 0, "missing_in_2b_tax_amount": 0, "mismatched_count": 0, "mismatched_tax_amount": 0},
                "mismatch_breakdown": {},
                "deferred_itc": {"opening_balance": 0, "added_this_period": 0, "claimed_this_period": 0, "closing_balance": 0, "caption": "No deferred ITC data."},
                "top_mismatches": []
            })
            
        results = ITCReconciliationResult.objects.filter(run=run)
        
        matched = results.filter(match_status='MATCHED')
        missing = results.filter(match_status='MISSING_IN_2B')
        mismatched = results.filter(match_status__in=MISMATCH_STATUSES)
        
        def get_tax(qs):
            total = 0
            for r in qs:
                if r.purchase_snapshot:
                    items = r.purchase_snapshot.snapshot_json.get('items_by_rate', {})
                    for rt, d in items.items():
                        total += d.get('igst', 0) + d.get('cgst', 0) + d.get('sgst', 0)
            return total
            
        summary = {
            "matched_count": matched.count(),
            "matched_tax_amount": get_tax(matched),
            "missing_in_2b_count": missing.count(),
            "missing_in_2b_tax_amount": get_tax(missing),
            "mismatched_count": mismatched.count(),
            "mismatched_tax_amount": get_tax(mismatched)
        }
        
        breakdown = {}
        top_mismatches = []
        for r in mismatched:
            tax = get_tax([r])
            reasons = r.mismatch_reasons or [r.match_status]
            for reason in reasons:
                breakdown[reason] = breakdown.get(reason, 0) + 1
            
            top_mismatches.append({
                "supplier_gstin": r.purchase_snapshot.snapshot_json.get('distributor_gstin') if r.purchase_snapshot else "",
                "invoice_no": r.purchase_snapshot.document_number if r.purchase_snapshot else "",
                "invoice_date": r.purchase_snapshot.document_date if r.purchase_snapshot else "",
                "taxable_value": sum(d.get('taxable_amount', 0) for d in r.purchase_snapshot.snapshot_json.get('items_by_rate', {}).values()) if r.purchase_snapshot else 0,
                "tax_amount": tax,
                "mismatch_reason": ", ".join(reasons)
            })
            
        top_mismatches = sorted(top_mismatches, key=lambda x: x['tax_amount'], reverse=True)[:5]
        
        deferred = DeferredITCEntry.objects.filter(purchase_invoice__outlet=outlet, original_period=fp)
        added = sum(float(d.iamt or 0) + float(d.camt or 0) + float(d.samt or 0) for d in deferred)
        claimed = sum(float(d.iamt or 0) + float(d.camt or 0) + float(d.samt or 0) for d in DeferredITCEntry.objects.filter(purchase_invoice__outlet=outlet, claimed_period=fp))
        
        stats = {
            "total_invoices": matched.count() + missing.count() + mismatched.count(),
            "matched": matched.count(),
            "missing_in_2b": missing.count(),
            "mismatched": mismatched.count()
        }
        
        return Response({
            "status": "COMPLETED" if run else "PENDING",
            "stats": stats,
            "summary": summary,
            "mismatch_breakdown": breakdown,
            "deferred_itc": {
                "opening_balance": 0, # Mocked opening balance logic for MVP
                "newly_deferred": added,
                "claimed_this_period": claimed,
                "total_deferred_balance": added - claimed,
                "caption": "Deferred ITC summary for the period."
            },
            "top_mismatches": top_mismatches
        })

class GSTExportView(APIView):
    permission_classes = [CanExportGST]
    
    def get(self, request, fp, export_type):
        outlet = get_current_outlet(request)
        if not outlet:
            return Response({"error": "No outlet found"}, status=404)
            
        notice = incomplete_notice(ensure_period_snapshots(outlet, fp))
        if notice and export_type != 'reconciliation':
            return Response({"error": notice, "detail": notice}, status=422)     # never hand out a return with gaps

        if export_type in ['gstr1', 'gstr1_json']:
            b = GSTR1Builder(outlet.gstin, fp)
            payload = b.generate_json()
            payload.pop('_metadata', None)       # our own validation notes are not part of the return file
            response = HttpResponse(json.dumps(payload, indent=2, default=float), content_type='application/json')
            response['Content-Disposition'] = f'attachment; filename="gstr1_{fp}.json"'
            return response
        elif export_type in ['gstr3b', 'gstr3b_json']:
            b = GSTR3BBuilder(outlet.gstin, fp)
            payload = b.generate_json()
            payload.pop('_metadata', None)
            response = HttpResponse(json.dumps(payload, indent=2, default=float), content_type='application/json')
            response['Content-Disposition'] = f'attachment; filename="gstr3b_{fp}.json"'
            return response
        elif export_type == 'reconciliation':
            # Simple CSV
            response = HttpResponse(content_type='text/csv')
            response['Content-Disposition'] = f'attachment; filename="reconciliation_{fp}.csv"'
            import csv
            writer = csv.writer(response)
            writer.writerow(['GSTIN', 'Invoice No', 'Status', 'Reasons'])
            
            run = ITCReconciliationRun.objects.filter(outlet=outlet, period=fp).order_by('-run_date').first()
            if run:
                results = ITCReconciliationResult.objects.filter(run=run)
                for r in results:
                    gstin = r.purchase_snapshot.snapshot_json.get('distributor_gstin', '') if r.purchase_snapshot else ''
                    inv = r.purchase_snapshot.document_number if r.purchase_snapshot else ''
                    writer.writerow([gstin, inv, r.match_status, ", ".join(r.mismatch_reasons)])
            return response
        return Response({"error": "Invalid export type"}, status=400)
