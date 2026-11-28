from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from rest_framework import generics, status
from rest_framework.views import APIView
from rest_framework.response import Response
from django.db import models, transaction
from django.utils import timezone
from .models import Quotation, QuotationItem
from .serializers import QuotationSerializer
from apps.core.permissions import IsAuthenticated, IsBillingStaffOrAbove, assert_outlet_access
from apps.billing.camel_case_helper import convert_dict_to_camel_case
from .views import SaleCreateView


def _fit_decimals(row, model):
    """
    Round each money / percent value to the places its column keeps. The screen sends exact figures (a bill discount typed
    in rupees is a percent such as 3.333333) and the serializer refused the whole quotation for one extra digit.
    """
    for field in model._meta.fields:
        if not isinstance(field, models.DecimalField) or row.get(field.name) in (None, ''):
            continue
        try:
            places = Decimal(1).scaleb(-field.decimal_places)
            row[field.name] = str(Decimal(str(row[field.name])).quantize(places, rounding=ROUND_HALF_UP))
        except (InvalidOperation, ValueError):
            pass                                   # not a usable number: the serializer says so


def _retail_prices(item, mrp):
    """
    (`rate`, `sale_rate`) of a retail line: the price per pack AFTER the line discount, as the screen sends it, and the
    price before it. The MRP used to be stored as the rate, which lost the discounted price.
    """
    sale_rate = item.get('saleRate') or item.get('sale_rate') or float(mrp or 0)
    rate = item.get('rate')
    if rate in (None, ''):
        rate = float(sale_rate) * (1 - float(item.get('discount_pct') or 0) / 100)
    return rate, sale_rate


def _customer_of_ledger(outlet, ledger_id):
    """The customer behind the ledger the cashier picked (made from it when it has none), or None."""
    from apps.accounts.family_accounts import customer_for_ledger
    from apps.accounts.models import Ledger
    ledger = Ledger.objects.select_related('linked_customer').filter(id=ledger_id, outlet=outlet).first()
    if ledger is None:
        return None
    return ledger.linked_customer or customer_for_ledger(outlet, ledger)

class QuotationListCreateView(generics.ListCreateAPIView):
    serializer_class = QuotationSerializer
    permission_classes = [IsBillingStaffOrAbove]

    # Disable DRF pagination for this view — return a plain list the frontend can use directly
    pagination_class = None

    def get_queryset(self):
        outlet_id = self.request.query_params.get('outletId')
        # select_related to avoid N+1 when expanding customer in the list
        qs = Quotation.objects.select_related('customer').prefetch_related('items').all().order_by('-created_at')
        if outlet_id:
            qs = qs.filter(outlet_id=outlet_id)
        return qs

    def list(self, request, *args, **kwargs):
        """Return camelCase so the frontend Quotation type aligns."""
        queryset = self.filter_queryset(self.get_queryset())
        serializer = self.get_serializer(queryset, many=True)
        results = [convert_dict_to_camel_case(item) for item in serializer.data]
        # Expand customer FK from UUID to a proper dict the frontend can use
        for i, q in enumerate(queryset):
            if q.customer_id:
                results[i]['customer'] = {
                    'id': str(q.customer.id),
                    'name': q.customer.name,
                    'phone': q.customer.phone or '',
                }
            else:
                results[i]['customer'] = None
        return Response(results)

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        from apps.billing.services import generate_quotation_number
        from apps.inventory.models import Batch
        from apps.core.models import Outlet
        
        # Clone request data to make it mutable
        data = request.data.copy()
        
        outlet_id = data.get('outletId')
        if not outlet_id:
            return Response({'outletId': 'Required.'}, status=status.HTTP_400_BAD_REQUEST)
        
        try:
            outlet = Outlet.objects.get(id=outlet_id)
        except Outlet.DoesNotExist:
            return Response({'outletId': 'Invalid outlet.'}, status=status.HTTP_400_BAD_REQUEST)

        # Map top-level camelCase fields to snake_case
        field_mapping = {
            'customerId': 'customer',
            'doctorName': 'doctor_name',
            'hospitalName': 'hospital_name',
            'discountAmount': 'discount_amount',
            'extraDiscountPct': 'extra_discount_pct',
            'extraDiscountRupees': 'extra_discount_rupees',
            'roundOff': 'round_off',
            'taxableAmount': 'taxable_amount',
            'cgstAmount': 'cgst_amount',
            'sgstAmount': 'sgst_amount',
            'igstAmount': 'igst_amount',
            'grandTotal': 'grand_total',
            'saleType': 'sale_type',
            'billingBasis': 'billing_basis',
            'placeOfSupply': 'place_of_supply',
            'isInterstate': 'is_interstate',
            'transporterId': 'transporter_id',
            'vehicleNo': 'vehicle_no',
        }
        for camel, snake in field_mapping.items():
            if camel in data:
                data[snake] = data.pop(camel)
                
        party_ledger_id = data.pop('partyLedgerId', None)
        if party_ledger_id:
            customer = _customer_of_ledger(outlet, party_ledger_id)
            if customer:
                data['customer'] = customer.id
        # Generate quotation number if not provided
        if not data.get('quotation_no'):
            data['quotation_no'] = generate_quotation_number(outlet_id)
            
        data['outlet'] = outlet.id
        
        # Prepare items snapshot
        items = data.get('items', [])
        for item in items:
            # Map item camelCase fields to snake_case
            item_mapping = {
                'qtyStrips': 'qty_strips',
                'qtyLoose': 'qty_loose',
                'freeQtyStrips': 'free_qty_strips',
                'freeQtyLoose': 'free_qty_loose',
                'discountPct': 'discount_pct',
                'gstRate': 'gst_rate',
                'taxableAmount': 'taxable_amount',
                'gstAmount': 'gst_amount',
                'totalAmount': 'total_amount',
                'hsnCode': 'hsn_code',
            }
            for camel, snake in item_mapping.items():
                if camel in item:
                    item[snake] = item.pop(camel)

            batch_id = item.get('batch') or item.get('batchId')
            if batch_id:
                try:
                    from django.core.exceptions import ValidationError
                    batch = Batch.objects.get(id=batch_id)
                    assert_outlet_access(request.user, batch.outlet_id)
                    item['medicine_name'] = batch.product.name
                    item['batch_no'] = batch.batch_no
                    item['expiry_date'] = batch.expiry_date  # snapshot for display
                    item['pack_size'] = batch.pack_size or 1
                    item['mrp'] = float(batch.mrp) if batch.mrp else 0
                    
                    sale_type = data.get('sale_type', 'RETAIL')
                    if sale_type == 'WHOLESALE':
                        item['rate'] = float(item.get('rate', 0) or item.get('ptr', 0) or batch.mrp or 0)
                        item['ptr'] = float(item.get('ptr', 0) or getattr(batch, 'ptr', batch.mrp or 0))
                        item['pts'] = float(item.get('pts', 0) or getattr(batch, 'pts', batch.mrp or 0))
                        item['sale_rate'] = float(item.get('rate', 0) or batch.mrp or 0)
                    else:
                        item['rate'], item['sale_rate'] = _retail_prices(item, batch.mrp)

                    item['batch'] = batch.id
                except (Batch.DoesNotExist, ValidationError):
                    # If batch doesn't exist or is invalid UUID (like 'mock'), populate defaults
                    item['medicine_name'] = item.get('name') or 'Custom Item'
                    item['batch_no'] = item.get('batchNo') or 'N/A'
                    item['mrp'] = float(item.get('mrp', 0))
                    
                    sale_type = data.get('sale_type', 'RETAIL')
                    if sale_type == 'WHOLESALE':
                        item['rate'] = float(item.get('rate', 0) or item.get('ptr', 0) or item.get('mrp', 0))
                        item['ptr'] = float(item.get('ptr', 0) or item.get('mrp', 0))
                        item['pts'] = float(item.get('pts', 0) or item.get('mrp', 0))
                        item['sale_rate'] = float(item.get('rate', 0) or item.get('mrp', 0))
                    else:
                        item['rate'], item['sale_rate'] = _retail_prices(item, item.get('mrp'))

                    item['batch'] = None

        _fit_decimals(data, Quotation)
        for item in items:
            _fit_decimals(item, QuotationItem)

        serializer = self.get_serializer(data=data)
        if not serializer.is_valid():
            print("Quotation Error:", serializer.errors)
            serializer.is_valid(raise_exception=True)
        self.perform_create(serializer)
        
        # Convert response to camelCase for the frontend
        response_data = convert_dict_to_camel_case(serializer.data)
        # Manually set fields that frontend expects from SalesInvoice response
        response_data['invoiceNo'] = response_data.get('quotationNo')
        
        headers = self.get_success_headers(serializer.data)
        return Response(response_data, status=status.HTTP_201_CREATED, headers=headers)


class QuotationDetailView(generics.RetrieveUpdateDestroyAPIView):
    queryset = Quotation.objects.all()
    serializer_class = QuotationSerializer
    permission_classes = [IsBillingStaffOrAbove]

    def retrieve(self, request, *args, **kwargs):
        """Return camelCase so the frontend Quotation type aligns."""
        instance = self.get_object()
        serializer = self.get_serializer(instance)
        response_data = convert_dict_to_camel_case(serializer.data)
        # Expand customer FK from UUID to a proper dict the frontend can use
        if instance.customer_id:
            response_data['customer'] = {
                'id': str(instance.customer.id),
                'name': instance.customer.name,
                'phone': instance.customer.phone or '',
            }
        else:
            response_data['customer'] = None
        return Response(response_data)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        instance = self.get_object()
        if instance.status == 'converted':
            return Response({'detail': 'Cannot edit a converted quotation.'}, status=status.HTTP_400_BAD_REQUEST)

        from apps.inventory.models import Batch
        data = request.data.copy()
        
        if 'outletId' in data:
            data['outlet'] = data.pop('outletId')
        party_ledger_id = data.pop('partyLedgerId', None)
        if 'customerId' in data:
            data['customer'] = data.pop('customerId')
        if party_ledger_id:
            customer = _customer_of_ledger(instance.outlet, party_ledger_id)
            if customer:
                data['customer'] = customer.id

        # Map top-level camelCase fields to snake_case
        field_mapping = {
            'doctorName': 'doctor_name',
            'hospitalName': 'hospital_name',
            'discountAmount': 'discount_amount',
            'extraDiscountPct': 'extra_discount_pct',
            'extraDiscountRupees': 'extra_discount_rupees',
            'roundOff': 'round_off',
            'taxableAmount': 'taxable_amount',
            'cgstAmount': 'cgst_amount',
            'sgstAmount': 'sgst_amount',
            'igstAmount': 'igst_amount',
            'grandTotal': 'grand_total',
            'saleType': 'sale_type',
            'billingBasis': 'billing_basis',
            'placeOfSupply': 'place_of_supply',
            'isInterstate': 'is_interstate',
            'transporterId': 'transporter_id',
            'vehicleNo': 'vehicle_no',
        }
        for camel, snake in field_mapping.items():
            if camel in data:
                data[snake] = data.pop(camel)
            
        items = data.get('items', [])
        for item in items:
            # Map item camelCase fields to snake_case
            item_mapping = {
                'qtyStrips': 'qty_strips',
                'qtyLoose': 'qty_loose',
                'freeQtyStrips': 'free_qty_strips',
                'freeQtyLoose': 'free_qty_loose',
                'discountPct': 'discount_pct',
                'gstRate': 'gst_rate',
                'taxableAmount': 'taxable_amount',
                'gstAmount': 'gst_amount',
                'totalAmount': 'total_amount',
                'hsnCode': 'hsn_code',
            }
            for camel, snake in item_mapping.items():
                if camel in item:
                    item[snake] = item.pop(camel)

            batch_id = item.get('batch') or item.get('batchId')
            if batch_id:
                try:
                    batch = Batch.objects.get(id=batch_id)
                    assert_outlet_access(request.user, batch.outlet_id)
                    item['medicine_name'] = batch.product.name
                    item['batch_no'] = batch.batch_no
                    item['expiry_date'] = batch.expiry_date  # snapshot for display
                    item['pack_size'] = batch.pack_size or 1
                    item['mrp'] = float(batch.mrp) if batch.mrp else 0
                    
                    sale_type = data.get('sale_type', getattr(instance, 'sale_type', 'RETAIL'))
                    if sale_type == 'WHOLESALE':
                        item['rate'] = float(item.get('rate', 0) or item.get('ptr', 0) or batch.mrp or 0)
                        item['ptr'] = float(item.get('ptr', 0) or getattr(batch, 'ptr', batch.mrp or 0))
                        item['pts'] = float(item.get('pts', 0) or getattr(batch, 'pts', batch.mrp or 0))
                        item['sale_rate'] = float(item.get('rate', 0) or batch.mrp or 0)
                    else:
                        item['rate'], item['sale_rate'] = _retail_prices(item, batch.mrp)

                    item['batch'] = batch.id
                except Batch.DoesNotExist:
                    pass
                    
        _fit_decimals(data, Quotation)
        for item in items:
            _fit_decimals(item, QuotationItem)

        partial = True
        serializer = self.get_serializer(instance, data=data, partial=partial)
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)

        # Convert response to camelCase for the frontend
        response_data = convert_dict_to_camel_case(serializer.data)
        # Manually set fields that frontend expects from SalesInvoice response
        response_data['invoiceNo'] = response_data.get('quotationNo')

        return Response(response_data)


class QuotationConvertView(APIView):
    permission_classes = [IsBillingStaffOrAbove]

    @transaction.atomic
    def post(self, request, pk, *args, **kwargs):
        try:
            quotation = Quotation.objects.get(pk=pk)
        except Quotation.DoesNotExist:
            return Response({'detail': 'Quotation not found.'}, status=status.HTTP_404_NOT_FOUND)
        assert_outlet_access(request.user, quotation.outlet_id)

        if quotation.status == 'converted':
            return Response({'detail': 'Already converted.'}, status=status.HTTP_400_BAD_REQUEST)

        # To convert a quotation to an invoice, we use the same SaleCreate logic, 
        # but we construct the payload from the quotation.
        payload = {
            "outletId": str(quotation.outlet_id),
            "customerId": str(quotation.customer_id) if quotation.customer_id else None,
            "doctorId": request.data.get("doctorId"),
            "doctorName": request.data.get("doctorName") or quotation.doctor_name,
            "hospitalName": request.data.get("hospitalName") or quotation.hospital_name,
            "prescriptionNo": request.data.get("prescriptionNo"),
            "scheduleHData": request.data.get("scheduleHData"),
            "subtotal": quotation.subtotal,
            "discountAmount": quotation.discount_amount,
            "extraDiscountPct": quotation.extra_discount_pct,
            "taxableAmount": quotation.taxable_amount,
            "cgstAmount": quotation.cgst_amount,
            "sgstAmount": quotation.sgst_amount,
            "igstAmount": quotation.igst_amount,
            "grandTotal": quotation.grand_total,
            "paymentMode": request.data.get("paymentMode", "cash"),
            "cashPaid": request.data.get("cashPaid", quotation.grand_total),
            "upiPaid": request.data.get("upiPaid", 0),
            "cardPaid": request.data.get("cardPaid", 0),
            "creditGiven": request.data.get("creditGiven", 0),
            "amountPaid": request.data.get("amountPaid", quotation.grand_total),
            "amountDue": request.data.get("amountDue", 0),
            "items": []
        }

        for item in quotation.items.select_related('batch', 'batch__product').all():
            product_id = None
            schedule_type = "OTC"
            if item.batch_id and item.batch:
                product_id = str(item.batch.product_id)
                if item.batch.product:
                    schedule_type = item.batch.product.schedule_type or "OTC"

            payload["items"].append({
                "batchId": str(item.batch_id) if item.batch_id else None,
                "productId": product_id,
                "scheduleType": schedule_type,
                "qtyStrips": item.qty_strips,
                "qtyLoose": item.qty_loose,
                "rate": item.rate,
                "discountPct": item.discount_pct,
                "gstRate": item.gst_rate,
                "taxableAmount": item.taxable_amount,
                "gstAmount": item.gst_amount,
                "totalAmount": item.total_amount
            })

        # Inject the synthesized payload into the DRF request
        request._full_data = payload
        request._data = payload
        
        # Call SaleCreateView's post method directly with the existing DRF request
        sale_view = SaleCreateView()
        sale_view.request = request
        sale_view.format_kwarg = None
        sale_view.args = ()
        sale_view.kwargs = {}
        
        try:
            response = sale_view.post(request)
        except Exception as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)

        if response.status_code == 201:
            quotation.status = 'converted'
            quotation.converted_at = timezone.now()
            quotation.converted_to_invoice_id = response.data['id']
            quotation.save()
            return Response(response.data, status=status.HTTP_201_CREATED)

        return Response(response.data, status=response.status_code)

