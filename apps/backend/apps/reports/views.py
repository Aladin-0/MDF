import logging
import hashlib
from rest_framework.views import APIView
from rest_framework.response import Response
from apps.core.permissions import IsAdminStaff, CanAccessReports, IsAuthenticated
from rest_framework import status
from django.db.models import Sum, Count, Q
from datetime import datetime
from datetime import datetime, date
from django.core.cache import cache

from django.db.models import F
from apps.billing.models import SaleInvoice, SaleItem
from apps.core.models import Outlet
from apps.inventory.models import Batch
from apps.purchases.models import PurchaseInvoice, Distributor
from apps.accounts.models import Customer

logger = logging.getLogger(__name__)


def make_cache_key(*parts) -> str:
    """Build a safe Redis cache key from parts, hashing if needed."""
    raw = ':'.join(str(p) for p in parts if p is not None)
    if len(raw) > 200:
        raw = hashlib.md5(raw.encode()).hexdigest()
    return f"mf:{raw}"


def split_gst(gst_amount, outlet_gstin, party_gstin):
    """
    Compute CGST/SGST/IGST split based on inter-state logic.
    """
    outlet_gstin = outlet_gstin or ''
    party_gstin = party_gstin or ''
    
    if party_gstin and outlet_gstin and party_gstin[:2] != outlet_gstin[:2]:
        # Inter-state
        return {'cgst': 0, 'sgst': 0, 'igst': gst_amount}
    else:
        # Intra-state
        half = round(gst_amount / 2, 2)
        return {'cgst': half, 'sgst': half, 'igst': 0}


class SalesDailyReportView(APIView):
    """
    GET /api/v1/reports/sales/daily/?outletId=xxx&date=YYYY-MM-DD

    Get daily sales report with summary cards and chart data.
    """

    permission_classes = [CanAccessReports]

    def get(self, request, *args, **kwargs):
        """
        Get daily sales report.

        Query parameters:
        - outletId: Outlet UUID to filter invoices (required)
        - date: Report date in YYYY-MM-DD format (default: today)

        Returns:
        {
            "rows": [{ "date", "invoiceCount", "totalSales", "totalDiscount", "totalTax", "paymentBreakdown": { "cash", "upi", "card", "credit" } }],
            "summary": [{ "label", "value", "change", "trend" }],
            "chartData": [{ "date", "sales", "bills" }]
        }
        """

        outlet_id = request.query_params.get('outletId')
        date_str = request.query_params.get('date')

        # Validate outlet
        try:
            outlet = Outlet.objects.get(id=outlet_id)
        except Outlet.DoesNotExist:
            return Response(
                {'detail': f'Outlet {outlet_id} not found'},
                status=status.HTTP_404_NOT_FOUND
            )

        # Parse date (default to today)
        if date_str:
            try:
                target_date = datetime.strptime(date_str, '%Y-%m-%d').date()
            except ValueError:
                return Response(
                    {'detail': 'Invalid date format. Use YYYY-MM-DD'},
                    status=status.HTTP_400_BAD_REQUEST
                )
        else:
            target_date = datetime.now().date()

        logger.info(f"Generating daily sales report for {outlet.name} on {target_date}")

        # Query sales for the target date (exclude return invoices)
        invoices = SaleInvoice.objects.filter(
            outlet=outlet,
            invoice_date__date=target_date,
            is_return=False,
        )

        # Calculate aggregates
        total_invoices = invoices.count()
        total_sales = invoices.aggregate(total=Sum('grand_total'))['total'] or 0
        total_discount = invoices.aggregate(total=Sum('discount_amount'))['total'] or 0

        # Sale returns for this date
        from apps.billing.models import SalesReturn
        return_invoices = SaleInvoice.objects.filter(
            outlet=outlet,
            invoice_date__date=target_date,
            is_return=True,
        )
        return_agg = return_invoices.aggregate(total=Sum('grand_total'), cnt=Count('id'))
        total_return_amount = float(return_agg['total'] or 0)
        total_return_count  = int(return_agg['cnt'] or 0)
        net_sales = float(total_sales) - total_return_amount

        # Calculate total tax (CGST + SGST + IGST)
        cgst_total = invoices.aggregate(total=Sum('cgst_amount'))['total'] or 0
        sgst_total = invoices.aggregate(total=Sum('sgst_amount'))['total'] or 0
        igst_total = invoices.aggregate(total=Sum('igst_amount'))['total'] or 0
        total_tax = cgst_total + sgst_total + igst_total

        # Payment breakdown
        payment_breakdown = {
            'cash': float(invoices.filter(payment_mode='cash').aggregate(total=Sum('grand_total'))['total'] or 0),
            'upi': float(invoices.filter(payment_mode='upi').aggregate(total=Sum('grand_total'))['total'] or 0),
            'card': float(invoices.filter(payment_mode='card').aggregate(total=Sum('grand_total'))['total'] or 0),
            'credit': float(invoices.filter(payment_mode='credit').aggregate(total=Sum('grand_total'))['total'] or 0),
        }

        # Build rows (single row for single day report)
        rows = [{
            'date': target_date.isoformat(),
            'invoiceCount': total_invoices,
            'grossSales': float(total_sales),
            'totalSales': net_sales,          # Net after returns
            'salesReturnAmount': total_return_amount,
            'salesReturnCount': total_return_count,
            'totalDiscount': float(total_discount),
            'totalTax': float(total_tax),
            'paymentBreakdown': payment_breakdown,
        }]

        # Summary cards
        avg_bill_value = float(total_sales / total_invoices) if total_invoices > 0 else 0

        summary = [
            {
                'label': 'Net Sales',
                'value': f'₹{net_sales:,.0f}',
                'change': 0,
                'trend': 'neutral',
            },
            {
                'label': 'Total Bills',
                'value': str(total_invoices),
                'change': 0,
                'trend': 'neutral',
            },
            {
                'label': 'Avg Bill Value',
                'value': f'₹{avg_bill_value:,.0f}',
                'change': 0,
                'trend': 'neutral',
            },
            {
                'label': 'GST Collected',
                'value': f'₹{total_tax:,.0f}',
                'change': 0,
                'trend': 'neutral',
            },
            {
                'label': 'Sale Returns',
                'value': f'₹{total_return_amount:,.0f}',
                'change': 0,
                'trend': 'neutral',
            },
        ]

        # Chart data (single data point for single day)
        chart_data = [{
            'date': target_date.isoformat(),
            'sales': net_sales,
            'grossSales': float(total_sales),
            'returns': total_return_amount,
            'bills': total_invoices,
        }]

        result = {
            'rows': rows,
            'summary': summary,
            'chartData': chart_data,
        }

        logger.info(f"Daily report: {total_invoices} bills, gross ₹{total_sales}, returns ₹{total_return_amount}, net ₹{net_sales}")
        return Response(result, status=status.HTTP_200_OK)


class GSTR1ReportView(APIView):
    """
    GET /api/v1/reports/gst/gstr1/?from=YYYY-MM-DD&to=YYYY-MM-DD&outletId=xxx

    Generate GSTR-1 compatible GST summary grouped by HSN code.
    Matches the GSTSummary + GSTReportRow TypeScript interfaces exactly.
    """

    permission_classes = [CanAccessReports]

    def get(self, request, *args, **kwargs):
        outlet_id = request.query_params.get('outletId')
        from_str = request.query_params.get('start_date') or request.query_params.get('start') or request.query_params.get('from')
        to_str = request.query_params.get('end_date') or request.query_params.get('end') or request.query_params.get('to')

        # Validate outlet
        try:
            outlet = Outlet.objects.get(id=outlet_id)
        except Outlet.DoesNotExist:
            return Response(
                {'detail': f'Outlet {outlet_id} not found'},
                status=status.HTTP_404_NOT_FOUND
            )

        # Parse date range
        try:
            from_date = datetime.strptime(from_str, '%Y-%m-%d').date()
            to_date = datetime.strptime(to_str, '%Y-%m-%d').date()
        except (ValueError, TypeError):
            return Response(
                {'detail': 'Invalid date format. Use YYYY-MM-DD for `from` and `to`.'},
                status=status.HTTP_400_BAD_REQUEST
            )

        logger.info(f"Generating GSTR-1 for {outlet.name} from {from_date} to {to_date}")

        # Fetch all sale items in the date range for this outlet (excluding returns)
        sale_items = SaleItem.objects.filter(
            invoice__outlet=outlet,
            invoice__invoice_date__date__range=(from_date, to_date),
            qty_strips__gt=0,  # exclude returns (negative qty)
        ).select_related('batch__product', 'invoice', 'invoice__customer')

        # Group by HSN code
        hsn_groups: dict = {}
        outlet_gstin = outlet.gstin
        for item in sale_items:
            hsn_code = (
                item.batch.product.hsn_code
                if item.batch and item.batch.product
                else 'UNKNOWN'
            )
            product_name = item.product_name
            gst_rate = float(item.gst_rate)

            if hsn_code not in hsn_groups:
                hsn_groups[hsn_code] = {
                    'hsnCode': hsn_code,
                    'productName': product_name,
                    'gstRate': gst_rate,
                    'taxableAmount': 0.0,
                    'cgstRate': gst_rate / 2,
                    'cgstAmount': 0.0,
                    'sgstRate': gst_rate / 2,
                    'sgstAmount': 0.0,
                    'igstRate': gst_rate,
                    'igstAmount': 0.0,
                    'totalTax': 0.0,
                    'totalAmount': 0.0,
                }

            taxable = float(item.taxable_amount)
            gst_amt = float(item.gst_amount)
            
            customer_gstin = item.invoice.customer.gstin if item.invoice.customer else None
            split = split_gst(gst_amt, outlet_gstin, customer_gstin)
            
            total = float(item.total_amount)

            hsn_groups[hsn_code]['taxableAmount'] += taxable
            hsn_groups[hsn_code]['cgstAmount'] += split['cgst']
            hsn_groups[hsn_code]['sgstAmount'] += split['sgst']
            hsn_groups[hsn_code]['igstAmount'] += split['igst']
            hsn_groups[hsn_code]['totalTax'] += gst_amt
            hsn_groups[hsn_code]['totalAmount'] += total

        # Round all values to 2 decimal places
        rows = []
        for row in hsn_groups.values():
            rows.append({
                'hsnCode': row['hsnCode'],
                'productName': row['productName'],
                'taxableAmount': round(row['taxableAmount'], 2),
                'cgstRate': round(row['cgstRate'], 2),
                'cgstAmount': round(row['cgstAmount'], 2),
                'sgstRate': round(row['sgstRate'], 2),
                'sgstAmount': round(row['sgstAmount'], 2),
                'igstRate': round(row['igstRate'], 2),
                'igstAmount': round(row['igstAmount'], 2),
                'totalTax': round(row['totalTax'], 2),
                'totalAmount': round(row['totalAmount'], 2),
            })

        # Compute grand totals
        total_taxable = round(sum(r['taxableAmount'] for r in rows), 2)
        total_cgst = round(sum(r['cgstAmount'] for r in rows), 2)
        total_sgst = round(sum(r['sgstAmount'] for r in rows), 2)
        total_igst = round(sum(r['igstAmount'] for r in rows), 2)
        total_tax = round(sum(r['totalTax'] for r in rows), 2)
        grand_total = round(sum(r['totalAmount'] for r in rows), 2)

        # Build GST rate slab breakup
        slab_map: dict = {}
        for row in rows:
            rate = row['cgstRate'] + row['sgstRate'] + row['igstRate']
            if rate not in slab_map:
                slab_map[rate] = {'rate': rate, 'taxableAmount': 0.0, 'taxAmount': 0.0}
            slab_map[rate]['taxableAmount'] += row['taxableAmount']
            slab_map[rate]['taxAmount'] += row['totalTax']
        gst_slab_breakup = [
            {
                'rate': round(s['rate'], 2),
                'taxableAmount': round(s['taxableAmount'], 2),
                'taxAmount': round(s['taxAmount'], 2),
            }
            for s in slab_map.values()
        ]

        result = {
            'period': {
                'from': from_date.isoformat(),
                'to': to_date.isoformat(),
                'period': 'custom',
            },
            'outletGstin': outlet.gstin or '',
            'outletName': outlet.name,
            'rows': rows,
            'totals': {
                'taxableAmount': total_taxable,
                'cgstAmount': total_cgst,
                'sgstAmount': total_sgst,
                'igstAmount': total_igst,
                'totalTax': total_tax,
                'totalAmount': grand_total,
            },
            'gstSlabBreakup': gst_slab_breakup,
        }

        logger.info(f"GSTR-1 report: {len(rows)} HSN groups, ₹{grand_total} total")
        return Response(result, status=status.HTTP_200_OK)


class SalesSummaryReportView(APIView):
    """GET /api/v1/reports/sales/summary/?from=&to="""
    permission_classes = [CanAccessReports]

    def get(self, request, *args, **kwargs):
        from django.db.models import Avg, F
        outlet_id = request.query_params.get('outletId')
        from_str = request.query_params.get('from')
        to_str = request.query_params.get('to')

        try:
            outlet = Outlet.objects.get(id=outlet_id)
        except Outlet.DoesNotExist:
            return Response({'detail': 'Outlet not found'}, status=status.HTTP_404_NOT_FOUND)

        qs = SaleInvoice.objects.filter(outlet=outlet, is_return=False)
        if from_str:
            try:
                qs = qs.filter(invoice_date__date__gte=datetime.strptime(from_str, '%Y-%m-%d').date())
            except ValueError:
                pass
        if to_str:
            try:
                qs = qs.filter(invoice_date__date__lte=datetime.strptime(to_str, '%Y-%m-%d').date())
            except ValueError:
                pass

        totals = qs.aggregate(
            total_sales=Sum('grand_total'),
            total_invoices=Count('id'),
            total_discount=Sum('discount_amount'),
            total_cgst=Sum('cgst_amount'),
            total_sgst=Sum('sgst_amount'),
            total_igst=Sum('igst_amount'),
            total_cash=Sum('cash_paid'),
            total_upi=Sum('upi_paid'),
            total_card=Sum('card_paid'),
            total_credit=Sum('credit_given'),
        )

        total_invoices = totals['total_invoices'] or 0
        gross_sales = float(totals['total_sales'] or 0)
        total_gst = float((totals['total_cgst'] or 0) + (totals['total_sgst'] or 0) + (totals['total_igst'] or 0))

        # Returns in the same date range
        return_qs = SaleInvoice.objects.filter(outlet=outlet, is_return=True)
        if from_str:
            try:
                return_qs = return_qs.filter(invoice_date__date__gte=datetime.strptime(from_str, '%Y-%m-%d').date())
            except ValueError:
                pass
        if to_str:
            try:
                return_qs = return_qs.filter(invoice_date__date__lte=datetime.strptime(to_str, '%Y-%m-%d').date())
            except ValueError:
                pass
        return_totals = return_qs.aggregate(
            total_return=Sum('grand_total'),
            return_count=Count('id'),
        )
        total_return_amount = float(return_totals['total_return'] or 0)
        total_return_count  = int(return_totals['return_count'] or 0)
        net_sales = gross_sales - total_return_amount

        avg_invoice = gross_sales / total_invoices if total_invoices > 0 else 0

        # By day
        from django.db.models.functions import TruncDate
        by_day_qs = qs.annotate(day=TruncDate('invoice_date')).values('day').annotate(
            totalSales=Sum('grand_total'),
            invoiceCount=Count('id'),
        ).order_by('day')
        by_day = [{'date': row['day'].isoformat(), 'totalSales': float(row['totalSales'] or 0), 'invoiceCount': row['invoiceCount']} for row in by_day_qs]

        # Top products
        from apps.billing.models import SaleItem
        top_products_qs = SaleItem.objects.filter(
            invoice__in=qs
        ).values('product_name').annotate(
            qty=Sum('qty_strips'),
            totalAmount=Sum('total_amount'),
        ).order_by('-totalAmount')[:10]
        top_products = [{'productName': r['product_name'], 'qty': r['qty'], 'totalAmount': float(r['totalAmount'] or 0)} for r in top_products_qs]

        # Top staff
        from apps.accounts.models import Staff
        top_staff_qs = qs.values('billed_by__name').annotate(
            invoiceCount=Count('id'),
            totalAmount=Sum('grand_total'),
        ).order_by('-totalAmount')[:10]
        top_staff = [{'staffName': r['billed_by__name'] or 'Unknown', 'invoiceCount': r['invoiceCount'], 'totalAmount': float(r['totalAmount'] or 0)} for r in top_staff_qs]

        data = {
            'grossSales': gross_sales,
            'totalSales': net_sales,          # Net after returns
            'salesReturnAmount': total_return_amount,
            'salesReturnCount': total_return_count,
            'totalInvoices': total_invoices,
            'totalDiscount': float(totals['total_discount'] or 0),
            'totalGST': total_gst,
            'totalCashSales': float(totals['total_cash'] or 0),
            'totalUpiSales': float(totals['total_upi'] or 0),
            'totalCardSales': float(totals['total_card'] or 0),
            'totalCreditSales': float(totals['total_credit'] or 0),
            'avgInvoiceValue': round(avg_invoice, 2),
            'byDay': by_day,
            'topProducts': top_products,
            'topStaff': top_staff,
        }

        return Response({'success': True, 'data': data}, status=status.HTTP_200_OK)


class GSTR2ReportView(APIView):
    """GET /api/v1/reports/gst/gstr2/?from=&to="""
    permission_classes = [CanAccessReports]

    def get(self, request, *args, **kwargs):
        from apps.purchases.models import PurchaseInvoice, PurchaseItem
        outlet_id = request.query_params.get('outletId')
        from_str = request.query_params.get('from')
        to_str = request.query_params.get('to')

        try:
            outlet = Outlet.objects.get(id=outlet_id)
        except Outlet.DoesNotExist:
            return Response({'detail': 'Outlet not found'}, status=status.HTTP_404_NOT_FOUND)

        qs = PurchaseInvoice.objects.filter(outlet=outlet).select_related('distributor')
        if from_str:
            try:
                qs = qs.filter(invoice_date__gte=datetime.strptime(from_str, '%Y-%m-%d').date())
            except ValueError:
                pass
        if to_str:
            try:
                qs = qs.filter(invoice_date__lte=datetime.strptime(to_str, '%Y-%m-%d').date())
            except ValueError:
                pass

        rows = []
        total_taxable = total_cgst = total_sgst = total_igst = total_cess = total_amount = 0.0
        outlet_gstin = outlet.gstin
        for inv in qs:
            gst = float(inv.gst_amount)
            distributor_gstin = inv.distributor.gstin if inv.distributor else None
            split = split_gst(gst, outlet_gstin, distributor_gstin)

            taxable = float(inv.taxable_amount)
            cess = float(inv.cess_amount)
            grand = float(inv.grand_total)

            rows.append({
                'distributorName': inv.distributor.name,
                'distributorGSTIN': distributor_gstin or '',
                'invoiceNo': inv.invoice_no,
                'invoiceDate': inv.invoice_date.isoformat(),
                'taxableAmount': taxable,
                'cgstAmount': split['cgst'],
                'sgstAmount': split['sgst'],
                'igstAmount': split['igst'],
                'cessAmount': cess,
                'totalAmount': grand,
            })
            total_taxable += taxable
            total_cgst += split['cgst']
            total_sgst += split['sgst']
            total_igst += split['igst']
            total_cess += cess
            total_amount += grand

        period = f"{from_str or ''} to {to_str or ''}"
        return Response({
            'success': True,
            'data': {
                'period': period,
                'rows': rows,
                'summary': {
                    'totalTaxable': round(total_taxable, 2),
                    'totalCGST': round(total_cgst, 2),
                    'totalSGST': round(total_sgst, 2),
                    'totalIGST': round(total_igst, 2),
                    'totalCess': round(total_cess, 2),
                    'grandTotal': round(total_amount, 2),
                },
            }
        }, status=status.HTTP_200_OK)


class GSTR3BReportView(APIView):
    """GET /api/v1/reports/gst/gstr3b/?month=2026-03"""
    permission_classes = [CanAccessReports]

    def get(self, request, *args, **kwargs):
        from apps.purchases.models import PurchaseInvoice
        outlet_id = request.query_params.get('outletId')
        month_str = request.query_params.get('month')

        try:
            outlet = Outlet.objects.get(id=outlet_id)
        except Outlet.DoesNotExist:
            return Response({'detail': 'Outlet not found'}, status=status.HTTP_404_NOT_FOUND)

        if not month_str:
            return Response({'detail': 'month parameter required (format: YYYY-MM)'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            year, month = int(month_str.split('-')[0]), int(month_str.split('-')[1])
        except (ValueError, IndexError):
            return Response({'detail': 'Invalid month format. Use YYYY-MM'}, status=status.HTTP_400_BAD_REQUEST)

        # Outward supplies (GSTR-1 style)
        sales_qs = SaleInvoice.objects.filter(
            outlet=outlet,
            invoice_date__year=year,
            invoice_date__month=month,
            is_return=False,
        ).aggregate(
            taxable=Sum('taxable_amount'),
            cgst=Sum('cgst_amount'),
            sgst=Sum('sgst_amount'),
            igst=Sum('igst_amount'),
        )

        # Inward supplies (GSTR-2 style)
        purchases_qs = PurchaseInvoice.objects.filter(
            outlet=outlet,
            invoice_date__year=year,
            invoice_date__month=month,
        ).aggregate(
            taxable=Sum('taxable_amount'),
            gst=Sum('gst_amount'),
            cess=Sum('cess_amount'),
        )

        out_taxable = float(sales_qs['taxable'] or 0)
        out_cgst = float(sales_qs['cgst'] or 0)
        out_sgst = float(sales_qs['sgst'] or 0)
        out_igst = float(sales_qs['igst'] or 0)

        in_taxable = float(purchases_qs['taxable'] or 0)
        in_gst = float(purchases_qs['gst'] or 0)
        in_cgst = round(in_gst / 2, 2)
        in_sgst = round(in_gst / 2, 2)
        in_cess = float(purchases_qs['cess'] or 0)

        net_cgst = round(out_cgst - in_cgst, 2)
        net_sgst = round(out_sgst - in_sgst, 2)
        net_igst = round(out_igst, 2)

        return Response({
            'success': True,
            'data': {
                'month': month_str,
                'outwardSupplies': {'taxableValue': out_taxable, 'cgst': out_cgst, 'sgst': out_sgst, 'igst': out_igst, 'cess': 0},
                'inwardSupplies': {'taxableValue': in_taxable, 'cgst': in_cgst, 'sgst': in_sgst, 'igst': 0, 'cess': in_cess},
                'netTaxLiability': {'cgst': out_cgst, 'sgst': out_sgst, 'igst': out_igst, 'cess': 0, 'total': round(out_cgst + out_sgst + out_igst, 2)},
                'inputTaxCredit': {'cgst': in_cgst, 'sgst': in_sgst, 'igst': 0, 'cess': in_cess, 'total': round(in_cgst + in_sgst + in_cess, 2)},
                'netPayable': {'cgst': max(0, net_cgst), 'sgst': max(0, net_sgst), 'igst': max(0, net_igst), 'cess': 0, 'total': round(max(0, net_cgst) + max(0, net_sgst) + max(0, net_igst), 2)},
            }
        }, status=status.HTTP_200_OK)


class InventoryValuationView(APIView):
    """GET /api/v1/reports/inventory/valuation/"""
    # Open to all authenticated staff so every role (including billing_staff)
    # can see the total stock value on the inventory dashboard.
    permission_classes = [IsAuthenticated]

    def get(self, request, *args, **kwargs):
        from django.db.models import Count, FloatField, Q, Sum
        from django.db.models.functions import Cast, Coalesce, NullIf
        from apps.inventory.cache_utils import inventory_cache_version
        from apps.inventory.models import Batch, MasterProduct
        outlet_id = request.query_params.get('outletId')
        # ?summary=true: just the totals (a few hundred bytes). The Inventory page only needs those, and the
        # full answer is every product with every batch (about 580 KB for one outlet), which made the
        # Stock Value card arrive long after the other three.
        summary_only = request.query_params.get('summary', '').lower() in ('1', 'true', 'yes')

        # ── Redis Cache ─────────────────────────────────────────────────────
        # The key carries the inventory version, so an edit or an adjustment (which bump it) shows at once.
        # It used to be one key for 10 minutes that nothing refreshed.
        cache_key = make_cache_key('stock_val', outlet_id, 'summary' if summary_only else 'full', inventory_cache_version(outlet_id))
        cached = cache.get(cache_key)
        if cached is not None:
            return Response(cached, status=status.HTTP_200_OK)
        # ───────────────────────────────────────────────────────────────────

        try:
            outlet = Outlet.objects.get(id=outlet_id)
        except Outlet.DoesNotExist:
            return Response({'detail': 'Outlet not found'}, status=status.HTTP_404_NOT_FOUND)

        # a batch holding only loose units is stock too (this used to skip it: `qty_strips > 0`)
        in_stock = Batch.objects.filter(outlet=outlet, is_active=True).filter(Q(qty_strips__gt=0) | Q(qty_loose__gt=0))

        if summary_only:
            packs = Cast(F('qty_strips'), FloatField()) + Cast(F('qty_loose'), FloatField()) / Cast(Coalesce(NullIf(F('pack_size'), 0), 1), FloatField())
            rate = lambda name: Cast(F(name), FloatField())
            totals = in_stock.aggregate(
                purchase=Sum(packs * rate('purchase_rate')),
                landing=Sum(packs * Coalesce(rate('landing_rate'), rate('purchase_rate'))),
                mrp=Sum(packs * rate('mrp')),
                batches=Count('id'),
                products=Count('product_id', distinct=True),
            )
            purchase, landing, mrp = (round(totals[k] or 0.0, 2) for k in ('purchase', 'landing', 'mrp'))
            response_data = {
                'success': True,
                'data': {
                    'totalValuation': purchase,
                    'total_value_purchase': purchase,
                    'total_value_landing': landing,
                    'total_value_mrp': mrp,
                    'activeBatches': totals['batches'] or 0,
                    'totalProducts': totals['products'] or 0,
                },
                'meta': {'generatedAt': date.today().isoformat(), 'outletId': outlet_id, 'summary': True},
            }
            cache.set(cache_key, response_data, timeout=60)
            return Response(response_data, status=status.HTTP_200_OK)

        batches = in_stock.select_related('product').only(
            'id', 'batch_no', 'expiry_date', 'mrp', 'purchase_rate', 'landing_rate',
            'qty_strips', 'qty_loose', 'pack_size',
            'product__id', 'product__name', 'product__composition', 'product__manufacturer'
        ).order_by('product__name', 'expiry_date')

        # Group by product
        product_map = {}
        for batch in batches:
            product = batch.product
            if product is None:
                continue
            pid = str(product.id)
            if pid not in product_map:
                product_map[pid] = {
                    'productId': pid,
                    'productName': product.name,
                    'genericName': product.composition,
                    'manufacturer': product.manufacturer,
                    'totalQty': 0,
                    'valuation_purchase': 0.0,
                    'valuation_landing': 0.0,
                    'valuation_mrp': 0.0,
                    'purchaseRates': [],
                    'mrp': float(batch.mrp),
                    'batches': [],
                }
            
            effective_qty = float(batch.qty_strips + (batch.qty_loose / (batch.pack_size or 1)))
            val_purchase = effective_qty * float(batch.purchase_rate)
            val_landing = effective_qty * float(batch.landing_rate or batch.purchase_rate)
            val_mrp = effective_qty * float(batch.mrp)

            product_map[pid]['totalQty'] += batch.qty_strips
            product_map[pid]['valuation_purchase'] += val_purchase
            product_map[pid]['valuation_landing'] += val_landing
            product_map[pid]['valuation_mrp'] += val_mrp
            product_map[pid]['purchaseRates'].append(float(batch.purchase_rate))
            product_map[pid]['mrp'] = float(batch.mrp)
            product_map[pid]['batches'].append({
                'batchNo': batch.batch_no,
                'expiryDate': batch.expiry_date.isoformat(),
                'qty': batch.qty_strips,
                'qtyLoose': batch.qty_loose,
                'purchaseRate': float(batch.purchase_rate),
                'landingRate': float(batch.landing_rate) if batch.landing_rate else None,
                'mrp': float(batch.mrp),
                'valuation_purchase': round(val_purchase, 2),
                'valuation_landing': round(val_landing, 2),
                'valuation_mrp': round(val_mrp, 2),
                'valuation': round(val_purchase, 2),
            })

        products = []
        total_value_purchase = 0.0
        total_value_landing = 0.0
        total_value_mrp = 0.0

        for p in product_map.values():
            avg_rate = sum(p['purchaseRates']) / len(p['purchaseRates']) if p['purchaseRates'] else 0
            p['avgPurchaseRate'] = round(avg_rate, 2)
            p['valuationAmount'] = round(p['valuation_purchase'], 2)
            p['valuation_purchase'] = round(p['valuation_purchase'], 2)
            p['valuation_landing'] = round(p['valuation_landing'], 2)
            p['valuation_mrp'] = round(p['valuation_mrp'], 2)
            total_value_purchase += p['valuation_purchase']
            total_value_landing += p['valuation_landing']
            total_value_mrp += p['valuation_mrp']
            del p['purchaseRates']
            products.append(p)

        response_data = {
            'success': True,
            'data': {
                'totalValuation': round(total_value_purchase, 2),
                'total_value_purchase': round(total_value_purchase, 2),
                'total_value_landing': round(total_value_landing, 2),
                'total_value_mrp': round(total_value_mrp, 2),
                'totalProducts': len(products),
                'products': products,
            },
            'meta': {
                'generatedAt': date.today().isoformat(),
                'outletId': outlet_id,
            }
        }
        cache.set(cache_key, response_data, timeout=600)  # 10 min (refreshed sooner by an inventory edit)
        return Response(response_data, status=status.HTTP_200_OK)


class InventoryMovementReportView(APIView):
    """GET /api/v1/reports/inventory/movement/?productId=&from=&to="""
    permission_classes = [CanAccessReports]

    def get(self, request, *args, **kwargs):
        from apps.inventory.models import Batch, MasterProduct
        from apps.purchases.models import PurchaseItem
        from apps.billing.models import SaleItem, SalesReturnItem

        outlet_id = request.query_params.get('outletId')
        product_id = request.query_params.get('productId')
        from_str = request.query_params.get('from')
        to_str = request.query_params.get('to')

        try:
            outlet = Outlet.objects.get(id=outlet_id)
        except Outlet.DoesNotExist:
            return Response({'detail': 'Outlet not found'}, status=status.HTTP_404_NOT_FOUND)

        try:
            product = MasterProduct.objects.get(id=product_id)
        except MasterProduct.DoesNotExist:
            return Response({'detail': 'Product not found'}, status=status.HTTP_404_NOT_FOUND)

        from_date = None
        to_date = None
        if from_str:
            try:
                from_date = datetime.strptime(from_str, '%Y-%m-%d').date()
            except ValueError:
                pass
        if to_str:
            try:
                to_date = datetime.strptime(to_str, '%Y-%m-%d').date()
            except ValueError:
                pass

        # Get all batches for opening stock calc
        batches_qs = Batch.objects.filter(outlet=outlet, product=product)
        opening_stock = sum(b.qty_strips for b in batches_qs)
        closing_stock = opening_stock  # Will adjust below

        movements = []

        # Purchases
        purchase_items = PurchaseItem.objects.filter(
            invoice__outlet=outlet,
            master_product=product,
        ).select_related('invoice__distributor')
        if from_date:
            purchase_items = purchase_items.filter(invoice__invoice_date__gte=from_date)
        if to_date:
            purchase_items = purchase_items.filter(invoice__invoice_date__lte=to_date)

        for pi in purchase_items:
            movements.append({
                'date': pi.invoice.invoice_date.isoformat(),
                'type': 'purchase',
                'referenceNo': pi.invoice.invoice_no,
                'partyName': pi.invoice.distributor.name,
                'batchNo': pi.batch_no,
                'qtyIn': pi.actual_qty,
                'qtyOut': 0,
                'balanceAfter': None,
            })

        # Sales
        sale_items = SaleItem.objects.filter(
            invoice__outlet=outlet,
            batch__product=product,
        ).select_related('invoice__customer')
        if from_date:
            sale_items = sale_items.filter(invoice__invoice_date__date__gte=from_date)
        if to_date:
            sale_items = sale_items.filter(invoice__invoice_date__date__lte=to_date)

        for si in sale_items:
            movements.append({
                'date': si.invoice.invoice_date.date().isoformat(),
                'type': 'sale',
                'referenceNo': si.invoice.invoice_no,
                'partyName': si.invoice.customer.name if si.invoice.customer else 'Walk-in',
                'batchNo': si.batch_no,
                'qtyIn': 0,
                'qtyOut': abs(si.qty_strips),
                'balanceAfter': None,
            })

        # Sort by date
        movements.sort(key=lambda x: x['date'])

        # Calculate running balance
        balance = opening_stock
        for m in movements:
            balance = balance + m['qtyIn'] - m['qtyOut']
            m['balanceAfter'] = balance
        closing_stock = balance

        return Response({
            'success': True,
            'data': {
                'productId': str(product.id),
                'productName': product.name,
                'genericName': product.composition,
                'openingStock': opening_stock,
                'closingStock': closing_stock,
                'movements': movements,
            }
        }, status=status.HTTP_200_OK)


class ExpiryReportView(APIView):
    """GET /api/v1/reports/expiry/?days=30"""
    permission_classes = [CanAccessReports]

    def get(self, request, *args, **kwargs):
        from apps.inventory.models import Batch
        outlet_id = request.query_params.get('outletId')
        days = int(request.query_params.get('days', 30))

        # ── Redis Cache (10 min) — includes 'days' in key so filters work ──
        cache_key = make_cache_key('expiry', outlet_id, days)
        cached = cache.get(cache_key)
        if cached is not None:
            return Response(cached, status=status.HTTP_200_OK)
        # ───────────────────────────────────────────────────────────────────

        try:
            outlet = Outlet.objects.get(id=outlet_id)
        except Outlet.DoesNotExist:
            return Response({'detail': 'Outlet not found'}, status=status.HTTP_404_NOT_FOUND)

        today = date.today()
        cutoff = today + __import__('datetime').timedelta(days=days)

        batches = Batch.objects.filter(
            outlet=outlet,
            qty_strips__gt=0,
            is_active=True,
            expiry_date__lte=cutoff,
        ).select_related('product').only(
            'id', 'batch_no', 'expiry_date', 'mrp', 'purchase_rate', 'qty_strips',
            'product__id', 'product__name', 'product__composition', 'product__manufacturer'
        ).order_by('expiry_date')

        product_map = {}
        total_stock = 0
        for batch in batches:
            pid = str(batch.product.id)
            if pid not in product_map:
                product_map[pid] = {
                    'productId': pid,
                    'productName': batch.product.name,
                    'genericName': batch.product.composition,
                    'manufacturer': batch.product.manufacturer,
                    'batches': [],
                }
            days_to_expiry = (batch.expiry_date - today).days
            valuation = float(batch.qty_strips * batch.purchase_rate)
            total_stock += batch.qty_strips
            product_map[pid]['batches'].append({
                'batchNo': batch.batch_no,
                'expiryDate': batch.expiry_date.isoformat(),
                'daysToExpiry': days_to_expiry,
                'qtyStrips': batch.qty_strips,
                'mrp': float(batch.mrp),
                'purchaseRate': float(batch.purchase_rate),
                'valuationAtRisk': round(valuation, 2),
            })

        products = list(product_map.values())
        total_batches = sum(len(p['batches']) for p in products)

        response_data = {
            'success': True,
            'data': {
                'totalBatches': total_batches,
                'totalProducts': len(products),
                'totalStockAtRisk': total_stock,
                'products': products,
            },
            'meta': {'generatedAt': today.isoformat(), 'daysFilter': days},
        }
        cache.set(cache_key, response_data, timeout=600)  # 10 min
        return Response(response_data, status=status.HTTP_200_OK)


class StaffPerformanceReportView(APIView):
    """GET /api/v1/reports/staff/performance/?from=&to="""
    permission_classes = [CanAccessReports]

    def get(self, request, *args, **kwargs):
        from apps.accounts.models import Staff
        from django.db.models.functions import TruncDate
        outlet_id = request.query_params.get('outletId')
        from_str = request.query_params.get('from')
        to_str = request.query_params.get('to')

        # ── Redis Cache (2 min — sales data changes frequently) ─────────────
        cache_key = make_cache_key('staff_perf', outlet_id, from_str, to_str)
        cached = cache.get(cache_key)
        if cached is not None:
            return Response(cached, status=status.HTTP_200_OK)
        # ───────────────────────────────────────────────────────────────────

        try:
            outlet = Outlet.objects.get(id=outlet_id)
        except Outlet.DoesNotExist:
            return Response({'detail': 'Outlet not found'}, status=status.HTTP_404_NOT_FOUND)

        staff_members = Staff.objects.filter(outlet=outlet, is_active=True)
        data = []
        for staff in staff_members:
            qs = SaleInvoice.objects.filter(outlet=outlet, billed_by=staff, is_return=False)
            if from_str:
                try:
                    qs = qs.filter(invoice_date__date__gte=datetime.strptime(from_str, '%Y-%m-%d').date())
                except ValueError:
                    pass
            if to_str:
                try:
                    qs = qs.filter(invoice_date__date__lte=datetime.strptime(to_str, '%Y-%m-%d').date())
                except ValueError:
                    pass

            agg = qs.aggregate(
                total_invoices=Count('id'),
                total_sales=Sum('grand_total'),
                total_discount=Sum('discount_amount'),
            )
            total_invoices = agg['total_invoices'] or 0
            total_sales = float(agg['total_sales'] or 0)
            total_discount = float(agg['total_discount'] or 0)
            avg_val = total_sales / total_invoices if total_invoices > 0 else 0
            avg_disc_pct = (total_discount / total_sales * 100) if total_sales > 0 else 0

            by_day = list(
                qs.annotate(day=TruncDate('invoice_date'))
                .values('day')
                .annotate(invoiceCount=Count('id'), totalAmount=Sum('grand_total'))
                .order_by('day')
            )

            data.append({
                'staffId': str(staff.id),
                'staffName': staff.name,
                'role': staff.role,
                'totalInvoices': total_invoices,
                'totalSalesAmount': total_sales,
                'totalDiscountGiven': total_discount,
                'avgInvoiceValue': round(avg_val, 2),
                'avgDiscountPct': round(avg_disc_pct, 2),
                'salesByDay': [{'date': r['day'].isoformat(), 'invoiceCount': r['invoiceCount'], 'totalAmount': float(r['totalAmount'] or 0)} for r in by_day],
            })

        top_performer = max(data, key=lambda x: x['totalSalesAmount'])['staffName'] if data else None
        response_data = {
            'success': True,
            'data': data,
            'meta': {'from': from_str, 'to': to_str, 'topPerformer': top_performer},
        }
        cache.set(cache_key, response_data, timeout=120)  # 2 min
        return Response(response_data, status=status.HTTP_200_OK)


class BalanceSheetView(APIView):
    """
    GET /api/v1/reports/balance-sheet/?outletId=xxx

    Snapshot balance sheet: Assets (stock + receivables) vs Liabilities (payables).
    """

    permission_classes = [CanAccessReports]

    def get(self, request):
        outlet_id = request.GET.get('outletId') or str(request.user.outlet_id)

        # ── ASSETS ──────────────────────────────────────────────────────────────
        from apps.inventory.models import Batch
        from apps.accounts.models import Ledger
        from decimal import Decimal

        # 1. Stock value at purchase rate (qty_strips × purchase_rate per batch)
        stock_value = (
            Batch.objects.filter(outlet_id=outlet_id, qty_strips__gt=0, is_active=True)
            .aggregate(total=Sum(F('qty_strips') * F('purchase_rate')))['total'] or 0
        )

        ledgers = Ledger.objects.filter(outlet_id=outlet_id).select_related('group')
        
        receivables = Decimal('0')
        cash_and_bank = Decimal('0')
        payables = Decimal('0')
        other_assets = Decimal('0')
        other_liabilities = Decimal('0')
        
        for ledger in ledgers:
            bal = ledger.current_balance
            if ledger.group.nature == 'asset':
                if bal >= 0:
                    if ledger.group.name == 'Sundry Debtors':
                        receivables += bal
                    elif ledger.group.name in ['Cash in Hand', 'Bank Accounts']:
                        cash_and_bank += bal
                    else:
                        other_assets += bal
                else:
                    # Negative asset = liability
                    other_liabilities += abs(bal)
            elif ledger.group.nature == 'liability':
                if bal >= 0:
                    if ledger.group.name == 'Sundry Creditors':
                        payables += bal
                    else:
                        other_liabilities += bal
                else:
                    # Negative liability = asset
                    other_assets += abs(bal)

        total_assets = float(stock_value) + float(receivables) + float(cash_and_bank) + float(other_assets)
        total_liabilities = float(payables) + float(other_liabilities)
        net_worth = total_assets - total_liabilities

        # ── Breakdown details ────────────────────────────────────────────────────
        batch_count = Batch.objects.filter(outlet_id=outlet_id, qty_strips__gt=0, is_active=True).count()
        customer_count = Ledger.objects.filter(outlet_id=outlet_id, group__name='Sundry Debtors', current_balance__gt=0).count()
        distributor_count = Ledger.objects.filter(outlet_id=outlet_id, group__name='Sundry Creditors', current_balance__gt=0).count()

        return Response({
            'success': True,
            'data': {
                'asOfDate': date.today().isoformat(),
                'assets': {
                    'currentStock': float(stock_value),
                    'receivables': float(receivables),
                    'cashAndBank': float(cash_and_bank),
                    'otherAssets': float(other_assets),
                    'totalAssets': round(total_assets, 2),
                    'breakdown': {
                        'batchCount': batch_count,
                        'customersWithOutstanding': customer_count,
                    },
                },
                'liabilities': {
                    'payables': float(payables),
                    'otherLiabilities': float(other_liabilities),
                    'totalLiabilities': round(total_liabilities, 2),
                    'breakdown': {
                        'distributorsWithOutstanding': distributor_count,
                    },
                },
                'netWorth': round(net_worth, 2),
            }
        }, status=status.HTTP_200_OK)


class GSTR2AReconciliationView(APIView):
    """
    POST /api/v1/reports/gstr2a/

    Body: { "gstin": "27ABC123", "from": "2026-01-01", "to": "2026-03-31" }

    Reconcile our purchase invoices against GSTR-2A data.
    Phase 3: uses mock GSTR-2A data. Phase 4 will wire real GSTN API.
    """

    permission_classes = [CanAccessReports]

    def post(self, request):
        gstin = request.data.get('gstin', '')
        from_date = request.data.get('from', '')
        to_date = request.data.get('to', '')

        if not all([gstin, from_date, to_date]):
            return Response(
                {'success': False, 'error': 'gstin, from, and to are required'},
                status=status.HTTP_400_BAD_REQUEST
            )

        # Only the caller's own outlet. A GSTIN is printed on every invoice: filtering by the one in the body handed any
        # outlet's suppliers and purchases to anyone who typed it.
        outlet = getattr(request.user, 'outlet', None)
        if outlet is None or gstin.strip().upper() != (outlet.gstin or '').strip().upper():
            return Response({'success': False, 'error': 'This GSTIN does not belong to your outlet.'},
                            status=status.HTTP_403_FORBIDDEN)

        our_invoices_qs = PurchaseInvoice.objects.filter(
            outlet=outlet,
            status='POSTED',
            invoice_date__gte=from_date,
            invoice_date__lte=to_date,
        ).select_related('distributor').order_by('invoice_date')

        our_invoices = [
            {
                'supplierGstin': inv.distributor.gstin or '',
                'supplierName': inv.distributor.name,
                'invoiceNo': inv.invoice_no,
                'invoiceDate': inv.invoice_date.isoformat(),
                'totalAmount': float(inv.grand_total),
                'gstAmount': float(inv.gst_amount),
            }
            for inv in our_invoices_qs
        ]

        # ── Mock GSTR-2A data (Phase 4 will call GSTN API) ──────────────────────
        # In production this comes from: https://api.gst.gov.in/taxpayerapi/v1.1/returns/gstr2a
        gstr2a_data = [
            {
                'supplierGstin': our_invoices[0]['supplierGstin'] if our_invoices else '27XYZ456ABC1Z5',
                'supplierName': our_invoices[0]['supplierName'] if our_invoices else 'Mock Supplier A',
                'invoiceNo': our_invoices[0]['invoiceNo'] if our_invoices else 'MOCK-001',
                'invoiceDate': our_invoices[0]['invoiceDate'] if our_invoices else from_date,
                'totalAmount': our_invoices[0]['totalAmount'] if our_invoices else 15000.0,
                'gstAmount': our_invoices[0]['gstAmount'] if our_invoices else 1350.0,
            },
            {
                'supplierGstin': '29DEF789GHI2Z3',
                'supplierName': 'Mock Pharma Distributor',
                'invoiceNo': 'GSTR2A-UNMATCHED-001',
                'invoiceDate': from_date,
                'totalAmount': 28500.0,
                'gstAmount': 2565.0,
            },
        ]

        # ── Reconciliation logic ──────────────────────────────────────────────────
        matched = []
        our_only = []
        gstr2a_only = []

        gstr2a_lookup = {
            (g['supplierGstin'], g['invoiceNo']): g
            for g in gstr2a_data
        }
        our_lookup = {
            (o['supplierGstin'], o['invoiceNo']): o
            for o in our_invoices
        }

        for key, our in our_lookup.items():
            if key in gstr2a_lookup:
                g = gstr2a_lookup[key]
                variance = round(float(our['totalAmount']) - float(g['totalAmount']), 2)
                matched.append({**our, 'gstr2aAmount': g['totalAmount'], 'variance': variance})
            else:
                our_only.append(our)

        for key, g in gstr2a_lookup.items():
            if key not in our_lookup:
                gstr2a_only.append(g)

        total_gstr2a = sum(float(g['totalAmount']) for g in gstr2a_data)
        total_ours = sum(float(o['totalAmount']) for o in our_invoices)
        total_variance = sum(abs(m['variance']) for m in matched)

        return Response({
            'success': True,
            'data': {
                'gstin': gstin,
                'period': {'from': from_date, 'to': to_date},
                'summary': {
                    'ourInvoices': len(our_invoices),
                    'gstr2aInvoices': len(gstr2a_data),
                    'matched': len(matched),
                    'ourOnly': len(our_only),
                    'gstr2aOnly': len(gstr2a_only),
                    'totalOurAmount': round(total_ours, 2),
                    'totalGstr2aAmount': round(total_gstr2a, 2),
                    'totalVariance': round(total_variance, 2),
                },
                'matched': matched,
                'ourOnly': our_only,
                'gstr2aOnly': gstr2a_only,
                'note': 'GSTR-2A data is mocked. Phase 4 will integrate live GSTN API.',
            }
        }, status=status.HTTP_200_OK)

class ScheduleReportView(APIView):
    """GET /api/v1/reports/schedule/?outletId=&schedule_type=&from=&to=
    
    If schedule_type is empty, returns data for ALL scheduled drug types.
    Returns per-schedule_type summary + full line-item sales & purchases.
    """
    permission_classes = [CanAccessReports]

    SCHEDULE_LABELS = {
        'OTC':       'OTC / General',
        'G':         'Schedule G',
        'H':         'Schedule H',
        'H1':        'Schedule H1 (Narcotic-like)',
        'X':         'Schedule X',
        'C':         'Schedule C (Biological)',
        'Narcotic':  'Narcotic (NDPS)',
        'Ayurvedic': 'Ayurvedic / Herbal',
        'Surgical':  'Surgical / Device',
        'Cosmetic':  'Cosmetic',
        'Veterinary':'Veterinary',
    }

    def get(self, request, *args, **kwargs):
        from apps.billing.models import SaleItem
        from apps.purchases.models import PurchaseItem

        outlet_id = request.query_params.get('outletId')
        schedule_type = request.query_params.get('schedule_type', '')  # empty = all
        from_str = request.query_params.get('from')
        to_str = request.query_params.get('to')

        if not outlet_id:
            return Response({'detail': 'Outlet ID required'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            outlet = Outlet.objects.get(id=outlet_id)
        except Outlet.DoesNotExist:
            return Response({'detail': 'Outlet not found'}, status=status.HTTP_404_NOT_FOUND)

        from_date = None
        to_date = None
        if from_str:
            try:
                from_date = datetime.strptime(from_str, '%Y-%m-%d').date()
            except ValueError:
                pass
        if to_str:
            try:
                to_date = datetime.strptime(to_str, '%Y-%m-%d').date()
            except ValueError:
                pass

        # ── Sales ───────────────────────────────────────────────────────────
        from apps.billing.models import ScheduleHRegister

        sale_qs = SaleItem.objects.filter(
            invoice__outlet=outlet,
            qty_strips__gt=0
        ).select_related(
            'invoice__customer', 'invoice__doctor', 'invoice__billed_by', 'batch__product'
        ).prefetch_related('schedule_h_register', 'invoice__prescription_images').order_by('-invoice__invoice_date')

        if schedule_type:
            sale_qs = sale_qs.filter(batch__product__schedule_type=schedule_type)
        # else: show ALL schedule types (no filter — include OTC too)

        if from_date:
            sale_qs = sale_qs.filter(invoice__invoice_date__date__gte=from_date)
        if to_date:
            sale_qs = sale_qs.filter(invoice__invoice_date__date__lte=to_date)

        sales_data = []
        for si in sale_qs:
            sched = si.batch.product.schedule_type if si.batch and si.batch.product else (si.schedule_type or '')
            inv = si.invoice
            cust = inv.customer

            # Schedule H/H1/X register entry (prescription details)
            try:
                reg = si.schedule_h_register
                rx_patient_name    = reg.patient_name or ''
                rx_patient_age     = reg.patient_age
                rx_patient_address = reg.patient_address or ''
                rx_doctor_name     = reg.doctor_name or ''
                
                # Smart lookup for Doctor profile if not directly attached
                doctor_obj = inv.doctor
                if not doctor_obj and rx_doctor_name:
                    from apps.accounts.models import Doctor
                    doctor_obj = Doctor.objects.filter(name__iexact=rx_doctor_name).first()
                
                rx_doctor_reg_no   = reg.doctor_reg_no or ''
                if not rx_doctor_reg_no or rx_doctor_reg_no.strip().upper() == 'N/A':
                    rx_doctor_reg_no = doctor_obj.registration_no if doctor_obj else ''
                    
                rx_prescription_no = reg.prescription_no or ''
            except Exception:
                rx_patient_name    = ''
                rx_patient_age     = None
                rx_patient_address = ''
                rx_doctor_name     = ''
                rx_doctor_reg_no   = inv.doctor.registration_no if inv.doctor else ''
                rx_prescription_no = ''
                
                doctor_obj = inv.doctor

            sales_data.append({
                # Invoice
                'date':          inv.invoice_date.isoformat(),
                'invoiceNo':     inv.invoice_no,
                'paymentMode':   inv.payment_mode or '',
                'grandTotal':    float(inv.grand_total),
                'discountAmount':float(inv.discount_amount),
                'cgst':          float(inv.cgst_amount),
                'sgst':          float(inv.sgst_amount),
                'billedBy':      inv.billed_by.name if inv.billed_by else '',
                # Customer
                'customerName':  cust.name if cust else 'Walk-in Customer',
                'customerPhone': cust.phone if cust else '',
                'customerAddress': cust.address if cust else '',
                'customerState': cust.state if cust else '',
                'customerDob': cust.dob.isoformat() if cust and cust.dob else '',
                'bloodGroup':    cust.blood_group if cust else '',
                'allergies':     cust.allergies if cust else [],
                'chronicConditions': cust.chronic_conditions if cust else [],
                # Doctor (from invoice relation or smart lookup)
                'doctorName':    doctor_obj.name if doctor_obj else (rx_doctor_name or 'Self'),
                'doctorPhone':   doctor_obj.phone if doctor_obj else '',
                'doctorRegNo':   doctor_obj.registration_no if doctor_obj else '',
                'doctorDegree':  doctor_obj.degree if doctor_obj else '',
                'doctorSpecialty': doctor_obj.specialty if doctor_obj else '',
                'doctorHospital': doctor_obj.hospital_name if doctor_obj else '',
                'doctorAddress': doctor_obj.address if doctor_obj else '',
                # Product
                'productName':   si.product_name,
                'composition':   si.composition or (si.batch.product.composition if si.batch and si.batch.product else ''),
                'packSize':      f'{si.pack_size} {si.pack_unit}' if si.pack_size else '',
                'saleMode':      si.sale_mode or 'strip',
                'batchNo':       si.batch_no,
                'expiryDate':    si.expiry_date.isoformat() if si.expiry_date else '',
                'mrp':           float(si.mrp),
                'saleRate':      float(si.sale_rate),
                'discountPct':   float(si.discount_pct),
                'gstRate':       float(si.gst_rate),
                'qtyStrips':     si.qty_strips,
                'qtyLoose':      si.qty_loose or 0,
                'qty':           si.qty_strips,
                'amount':        float(si.total_amount),
                # Schedule
                'scheduleType':  sched,
                'scheduleLabel': self.SCHEDULE_LABELS.get(sched, sched),
                # Prescription / Register (H1 / H / X)
                'rxPatientName':    rx_patient_name,
                'rxPatientAge':     rx_patient_age,
                'rxPatientAddress': rx_patient_address,
                'rxDoctorName':     rx_doctor_name,
                'rxDoctorRegNo':    rx_doctor_reg_no,
                'rxPrescriptionNo': rx_prescription_no,
                'rxPrescriptionImageUrl': next(
                    (request.build_absolute_uri(p.file.url) for p in inv.prescription_images.all() if p.is_active and p.file),
                    None,
                ),
            })

        # ── Purchases ────────────────────────────────────────────────────────
        purchase_qs = PurchaseItem.objects.filter(
            invoice__outlet=outlet
        ).select_related(
            'invoice__distributor', 'master_product'
        ).order_by('-invoice__invoice_date')

        if schedule_type:
            purchase_qs = purchase_qs.filter(master_product__schedule_type=schedule_type)
        # else: show ALL schedule types (no filter — include OTC too)

        if from_date:
            purchase_qs = purchase_qs.filter(invoice__invoice_date__gte=from_date)
        if to_date:
            purchase_qs = purchase_qs.filter(invoice__invoice_date__lte=to_date)

        purchases_data = []
        for pi in purchase_qs:
            sched = pi.master_product.schedule_type if pi.master_product else ''
            dist = pi.invoice.distributor
            purchases_data.append({
                'date': pi.invoice.invoice_date.isoformat(),
                'invoiceNo': pi.invoice.invoice_no,
                'supplierName': dist.name if dist else '',
                'supplierPhone': dist.phone if dist else '',
                'supplierGstin': dist.gstin if dist else '',
                'supplierCity': dist.city if dist else '',
                'productName': pi.master_product.name if pi.master_product else (pi.custom_product_name or ''),
                'batchNo': pi.batch_no,
                'expiryDate': pi.expiry_date.isoformat() if pi.expiry_date else '',
                'qty': pi.qty,
                'actualQty': pi.actual_qty,
                'purchaseRate': float(pi.purchase_rate),
                'amount': float(pi.total_amount),
                'scheduleType': sched,
                'scheduleLabel': self.SCHEDULE_LABELS.get(sched, sched),
            })

        # ── Per-schedule summary ─────────────────────────────────────────────
        from collections import defaultdict
        sale_summary = defaultdict(lambda: {'count': 0, 'qty': 0, 'amount': 0.0, 'label': ''})
        for s in sales_data:
            k = s['scheduleType']
            sale_summary[k]['count'] += 1
            sale_summary[k]['qty'] += s['qty']
            sale_summary[k]['amount'] += s['amount']
            sale_summary[k]['label'] = s['scheduleLabel']

        purchase_summary = defaultdict(lambda: {'count': 0, 'qty': 0, 'amount': 0.0, 'label': ''})
        for p in purchases_data:
            k = p['scheduleType']
            purchase_summary[k]['count'] += 1
            purchase_summary[k]['qty'] += p['actualQty']
            purchase_summary[k]['amount'] += p['amount']
            purchase_summary[k]['label'] = p['scheduleLabel']

        export_format = request.query_params.get('export_format', '').lower()
        if export_format == 'csv':
            import csv
            from django.http import HttpResponse
            response = HttpResponse(content_type='text/csv')
            response['Content-Disposition'] = f'attachment; filename="schedule_{schedule_type or "all"}_report.csv"'
            writer = csv.writer(response)
            writer.writerow([
                'Date', 'Invoice No', 'Type', 'Schedule', 'Product', 'Batch', 'Expiry Date',
                'Qty', 'Amount', 'Customer/Supplier', 'Doctor/City', 'Rx Prescription No'
            ])
            for s in sales_data:
                writer.writerow([
                    s['date'], s['invoiceNo'], 'Sale', s['scheduleLabel'], s['productName'], s['batchNo'], s['expiryDate'],
                    s['qty'], s['amount'], s['customerName'], s['doctorName'], s['rxPrescriptionNo']
                ])
            for p in purchases_data:
                writer.writerow([
                    p['date'], p['invoiceNo'], 'Purchase', p['scheduleLabel'], p['productName'], p['batchNo'], p['expiryDate'],
                    p['actualQty'], p['amount'], p['supplierName'], p['supplierCity'], ''
                ])
            return response

        return Response({
            'success': True,
            'data': {
                'scheduleType': schedule_type or 'ALL',
                'sales': sales_data,
                'purchases': purchases_data,
                'saleSummary': [
                    {'scheduleType': k, 'label': v['label'], 'invoices': v['count'],
                     'qty': v['qty'], 'amount': round(v['amount'], 2)}
                    for k, v in sale_summary.items()
                ],
                'purchaseSummary': [
                    {'scheduleType': k, 'label': v['label'], 'invoices': v['count'],
                     'qty': v['qty'], 'amount': round(v['amount'], 2)}
                    for k, v in purchase_summary.items()
                ],
            }
        }, status=status.HTTP_200_OK)


class BatchWiseReportView(APIView):
    """
    GET /api/v1/reports/batch-wise/
    """
    permission_classes = [CanAccessReports]

    def get(self, request, *args, **kwargs):
        from .services import BatchWiseReportService
        
        outlet_id = request.query_params.get('outletId')
        report_type = request.query_params.get('report_type', 'current_stock')
        date_from_str = request.query_params.get('date_from')
        date_to_str = request.query_params.get('date_to')
        search = request.query_params.get('search')
        product_id = request.query_params.get('product_id')
        expiry_within_days = int(request.query_params.get('expiry_within_days', 90))
        
        date_from = None
        date_to = None
        if date_from_str:
            try:
                date_from = datetime.strptime(date_from_str, '%Y-%m-%d').date()
            except ValueError:
                pass
        if date_to_str:
            try:
                date_to = datetime.strptime(date_to_str, '%Y-%m-%d').date()
            except ValueError:
                pass

        if not outlet_id:
            return Response({'detail': 'outletId is required'}, status=status.HTTP_400_BAD_REQUEST)

        # ── Redis Cache (5 min) — key includes all filter params for isolation ──
        cache_key = make_cache_key('batch_wise', outlet_id, report_type,
                                   date_from_str, date_to_str, search, product_id, expiry_within_days)
        cached = cache.get(cache_key)
        if cached is not None:
            return Response(cached, status=status.HTTP_200_OK)
        # ────────────────────────────────────────────────────────────────────────

        try:
            report_data = BatchWiseReportService.get_batch_wise_report(
                outlet_id=outlet_id,
                report_type=report_type,
                date_from=date_from,
                date_to=date_to,
                search=search,
                product_id=product_id,
                expiry_within_days=expiry_within_days
            )
            response_data = {'success': True, **report_data}
            cache.set(cache_key, response_data, timeout=300)  # 5 min
            return Response(response_data, status=status.HTTP_200_OK)
        except Exception as e:
            logger.exception("Error generating batch-wise report")
            return Response({'detail': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class BatchWiseReportExportView(APIView):
    """
    GET /api/v1/reports/batch-wise/export/
    """
    permission_classes = [CanAccessReports]  # Using same permission

    def get(self, request, *args, **kwargs):
        from .services import BatchWiseReportService
        
        outlet_id = request.query_params.get('outletId')
        report_type = request.query_params.get('report_type', 'current_stock')
        date_from_str = request.query_params.get('date_from')
        date_to_str = request.query_params.get('date_to')
        search = request.query_params.get('search')
        product_id = request.query_params.get('product_id')
        expiry_within_days = int(request.query_params.get('expiry_within_days', 90))
        export_format = request.query_params.get('export_format', 'csv').lower()
        
        date_from = None
        date_to = None
        if date_from_str:
            try:
                date_from = datetime.strptime(date_from_str, '%Y-%m-%d').date()
            except ValueError:
                pass
        if date_to_str:
            try:
                date_to = datetime.strptime(date_to_str, '%Y-%m-%d').date()
            except ValueError:
                pass

        if not outlet_id:
            return Response({'detail': 'outletId is required'}, status=status.HTTP_400_BAD_REQUEST)
            
        try:
            outlet = Outlet.objects.get(id=outlet_id)
        except Outlet.DoesNotExist:
            return Response({'detail': 'Outlet not found'}, status=status.HTTP_404_NOT_FOUND)

        try:
            report_data = BatchWiseReportService.get_batch_wise_report(
                outlet_id=outlet_id,
                report_type=report_type,
                date_from=date_from,
                date_to=date_to,
                search=search,
                product_id=product_id,
                expiry_within_days=expiry_within_days
            )
            
            if export_format == 'xlsx':
                return BatchWiseReportService.export_xlsx(report_data)
            elif export_format == 'pdf':
                context = {
                    'outlet': outlet,
                    'report_type': report_type.replace('_', ' ').title(),
                    'date_from': date_from,
                    'date_to': date_to,
                    'generated_by': getattr(request.user, 'name', None) or getattr(request.user, 'username', 'Unknown')
                }
                return BatchWiseReportService.export_pdf(report_data, context)
            else:
                return BatchWiseReportService.export_csv(report_data)
                
        except Exception as e:
            logger.exception(f"Error exporting batch-wise report as {export_format}")
            return Response({'detail': str(e)}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)


