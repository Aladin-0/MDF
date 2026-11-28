"""
A quotation saves with the figures the billing screen really sends.

Live, 28 Nov: three saves refused with "extra_discount_pct: no more than 5 digits in total" - a bill discount typed in
rupees is a percent such as 3.333333.
"""
from decimal import Decimal

from django.urls import reverse
from rest_framework import status

from apps.accounts.models import Customer, Ledger, LedgerGroup
from apps.billing.models import Quotation
from apps.billing.tests.base import BaseRevisionTestCase


class QuotationScreenPayloadTests(BaseRevisionTestCase):

    def setUp(self):
        super().setUp()
        self.billing_staff.role = 'billing_staff'
        self.billing_staff.user.role = 'billing_staff'
        self.billing_staff.save()
        self.billing_staff.user.save()
        self.authenticate_as(self.billing_staff)
        self.group, _ = LedgerGroup.objects.get_or_create(outlet=self.outlet, name='Sundry Debtors', defaults={'nature': 'asset'})
        self.ledger = Ledger.objects.create(outlet=self.outlet, name='Quote party', group=self.group,
                                            linked_customer=self.customer, phone=self.customer.phone)

    def body(self, **extra):
        """What `buildSalePayload` sends: camelCase, exact (long) percents, the ledger and the customer."""
        line = {
            'batchId': str(self.batch.id), 'name': 'X', 'batchNo': self.batch.batch_no, 'qtyStrips': 3, 'qtyLoose': 0,
            'freeQtyStrips': 0, 'freeQtyLoose': 0, 'saleMode': 'strip', 'mrp': 10, 'packSize': self.batch.pack_size,
            'rate': 9.67, 'discountPct': 3.3333333333333335, 'gstRate': 5, 'scheduleType': 'OTC',
            'taxableAmount': 18.1, 'gstAmount': 0.9, 'totalAmount': 19.0,
        }
        return {
            'outletId': str(self.outlet.id), 'partyLedgerId': str(self.ledger.id), 'customerId': str(self.customer.id),
            'saleType': 'RETAIL', 'billingBasis': 'MRP', 'items': [line], 'subtotal': 30, 'discountAmount': 11,
            'taxableAmount': 18.1, 'cgstAmount': 0.45, 'sgstAmount': 0.45, 'igstAmount': 0, 'cgst': 0.45, 'sgst': 0.45,
            'roundOff': 0.02, 'grandTotal': 19, 'extraDiscountPct': 34.482759, 'extraDiscountRupees': 10,
            'paymentMode': 'cash', 'cashPaid': 19, 'payments': [{'method': 'cash', 'amount': 19}], **extra,
        }

    def create(self, body):
        return self.client.post(reverse('quotation-list-create'), body, format='json')

    def test_rupee_discount_saves_and_comes_back_as_rupees(self):
        response = self.create(self.body())
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        quotation = Quotation.objects.get(id=response.data['id'])
        self.assertEqual(quotation.extra_discount_pct, Decimal('34.48'))
        self.assertEqual(quotation.extra_discount_rupees, Decimal('10.00'))
        self.assertEqual(quotation.round_off, Decimal('0.02'))
        self.assertEqual(quotation.grand_total, Decimal('19.00'))
        read = self.client.get(reverse('quotation-detail', kwargs={'pk': quotation.id}))
        self.assertEqual(Decimal(str(read.data['extraDiscountRupees'])), Decimal('10.00'))

    def test_retail_line_keeps_the_discounted_rate(self):
        response = self.create(self.body())
        line = Quotation.objects.get(id=response.data['id']).items.get()
        self.assertEqual(line.rate, Decimal('9.67'))
        self.assertEqual(line.sale_rate, line.mrp)
        self.assertEqual(line.discount_pct, Decimal('3.33'))
        self.assertEqual(line.total_amount, Decimal('19.00'))

    def test_a_line_without_a_rate_is_priced_from_the_mrp(self):
        body = self.body()
        del body['items'][0]['rate']
        body['items'][0]['discountPct'] = 10
        line = Quotation.objects.get(id=self.create(body).data['id']).items.get()
        self.assertEqual(line.rate, (line.mrp * Decimal('0.9')).quantize(Decimal('0.01')))

    def test_float_noise_in_amounts_is_rounded_not_refused(self):
        body = self.body(grandTotal=19.000000000000004, subtotal=30.000000000000004, extraDiscountRupees=None,
                         extraDiscountPct=0)
        body['items'][0]['totalAmount'] = 19.000000000000004
        response = self.create(body)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertIsNone(Quotation.objects.get(id=response.data['id']).extra_discount_rupees)

    def test_a_value_that_does_not_fit_is_still_refused(self):
        response = self.create(self.body(extraDiscountPct=100000))
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_saving_the_quotation_again_with_the_ledger(self):
        quotation_id = self.create(self.body()).data['id']
        response = self.client.put(reverse('quotation-detail', kwargs={'pk': quotation_id}),
                                   self.body(grandTotal=18), format='json')
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        quotation = Quotation.objects.get(id=quotation_id)
        self.assertEqual(quotation.customer_id, self.customer.id)
        self.assertEqual(quotation.grand_total, Decimal('18.00'))
        self.assertEqual(quotation.items.get().rate, Decimal('9.67'))

    def test_unlinked_ledger_whose_number_two_customers_share(self):
        for name in ('Asha', 'Ravi'):
            Customer.objects.create(outlet=self.outlet, name=name, phone='9812345678')
        ledger = Ledger.objects.create(outlet=self.outlet, name='Meena', group=self.group, phone='9812345678')
        body = self.body(partyLedgerId=str(ledger.id), customerId=str(ledger.id))
        response = self.create(body)
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        self.assertEqual(Quotation.objects.get(id=response.data['id']).customer.name, 'Meena')
