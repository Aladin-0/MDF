from django.http import HttpResponse
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.models import DebitNote
from apps.billing.models import Quotation, SaleInvoice, SalesReturn
from apps.billing.pdf import (
    render_purchase_pdf,
    render_purchase_return_pdf,
    render_quotation_html,
    render_quotation_pdf,
    render_sale_html,
    render_sale_pdf,
    render_sale_return_pdf,
)
from apps.core.permissions import IsAuthenticated, assert_outlet_access
from apps.purchases.models import PurchaseInvoice


def _pdf_response(pdf_bytes: bytes, filename: str, request) -> HttpResponse:
    download = request.query_params.get('download') in ('1', 'true', 'yes')
    disp = 'attachment' if download else 'inline'
    resp = HttpResponse(pdf_bytes, content_type='application/pdf')
    resp['Content-Disposition'] = f'{disp}; filename="{filename}.pdf"'
    return resp


def _resolve_outlet_obj(ModelClass, pk, request, select_related=()):
    outlet_id = request.query_params.get('outletId') or getattr(request.user, 'outlet_id', None)
    qs = ModelClass.objects
    if select_related:
        qs = qs.select_related(*select_related)
    obj = qs.filter(id=pk).first()
    if obj is None:
        return None, Response({'detail': 'Not found.'}, status=status.HTTP_404_NOT_FOUND)
    if outlet_id and str(obj.outlet_id) != str(outlet_id):
        return None, Response({'detail': 'Not found for outlet.'}, status=status.HTTP_404_NOT_FOUND)
    assert_outlet_access(request.user, obj.outlet_id)
    return obj, None


class SalePdfView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, sale_id):
        invoice, err = _resolve_outlet_obj(
            SaleInvoice, sale_id, request, select_related=('outlet', 'customer', 'patient', 'doctor', 'billed_by')
        )
        if err:
            return err
        paper = request.query_params.get('paper', 'a4')
        if request.query_params.get('output') == 'html':
            return HttpResponse(render_sale_html(invoice, paper=paper), content_type='text/html; charset=utf-8')
        pdf_bytes = render_sale_pdf(invoice, paper=paper)
        return _pdf_response(pdf_bytes, invoice.invoice_no or str(invoice.id), request)


class QuotationPdfView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        quotation, err = _resolve_outlet_obj(
            Quotation, pk, request, select_related=('outlet', 'customer', 'created_by')
        )
        if err:
            return err
        paper = request.query_params.get('paper', 'a4')
        if request.query_params.get('output') == 'html':
            return HttpResponse(render_quotation_html(quotation, paper=paper), content_type='text/html; charset=utf-8')
        pdf_bytes = render_quotation_pdf(quotation, paper=paper)
        return _pdf_response(pdf_bytes, quotation.quotation_no or str(quotation.id), request)


class SalesReturnPdfView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        sr, err = _resolve_outlet_obj(
            SalesReturn, pk, request, select_related=('outlet', 'original_sale', 'original_sale__customer')
        )
        if err:
            return err
        pdf_bytes = render_sale_return_pdf(sr)
        return _pdf_response(pdf_bytes, sr.return_no or str(sr.id), request)


class PurchasePdfView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, purchase_id):
        pi, err = _resolve_outlet_obj(PurchaseInvoice, purchase_id, request, select_related=('outlet', 'distributor'))
        if err:
            return err
        pdf_bytes = render_purchase_pdf(pi)
        return _pdf_response(pdf_bytes, pi.invoice_no or str(pi.id), request)


class PurchaseReturnPdfView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        dn, err = _resolve_outlet_obj(DebitNote, pk, request, select_related=('outlet', 'distributor'))
        if err:
            return err
        pdf_bytes = render_purchase_return_pdf(dn)
        return _pdf_response(pdf_bytes, dn.debit_note_no or str(dn.id), request)
