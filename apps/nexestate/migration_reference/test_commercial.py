import unittest
from commercial.rules import *
class CommercialTests(unittest.TestCase):
    def setUp(self):
        self.r=dict(name='R1',property='P',buyer='B',reservation_date='2026-01-01',expiry_date='2026-02-01',status='Active')
        self.q=dict(reservation='R1',buyer='B',property='P',quotation_date='2026-01-01',valid_until='2026-02-01',price=100,status='Accepted')
    def test_lead(self):
        with self.assertRaises(ValidationError): validate_lead(dict(lead_name='X',email='x',status='Converted'))
        validate_lead(dict(lead_name='X',email='x',status='New'))
    def test_reservation(self):
        validate_reservation(self.r,[],[],[],'2026-01-02')
        with self.assertRaises(ValidationError): validate_reservation(self.r,[dict(self.r,name='R2')],[],[],'2026-01-02')
        validate_reservation(self.r,[dict(self.r,name='R2',docstatus=2)],[],[],'2026-01-02')
    def test_committed(self):
        with self.assertRaises(ValidationError): validate_reservation(self.r,[],[dict(property='P',status='Allocated')],[],'2026-01-02')
    def test_price(self):
        self.assertEqual(quotation_price(100,10,90),90)
        with self.assertRaises(ValidationError): quotation_price(100,11,90)
    def test_quote(self):
        self.assertEqual(validate_quotation(self.q,self.r,'2026-01-02',90),100)
        with self.assertRaises(ValidationError): validate_quotation(self.q,self.r,'2026-03-01',90)
    def test_installments(self):
        rows=installments('100.01',dict(plan_type='Installment',number_of_installments=3,installment_frequency='Monthly',down_payment_percent=10),'2026-01-31')
        self.assertEqual(sum(x['amount'] for x in rows),Decimal('100.01')); self.assertEqual(rows[1]['due_date'],'2026-02-28'); self.assertEqual(rows[2]['due_date'],'2026-03-31')
    def test_unsupported_plan(self):
        with self.assertRaises(ValidationError): installments(100,dict(plan_type='Balloon'),'2026-01-01')
    def test_agreement(self):
        a=dict(name='A',buyer='B',property='P',sale_price=100,agreement_date='2026-01-02',status='Active'); validate_agreement(a,self.q)
        with self.assertRaises(ValidationError): validate_agreement(dict(a,sale_price=90),self.q)
    def test_allocation(self):
        a=dict(name='A',buyer='B',property='P',agreement_date='2026-01-02',status='Active'); x=dict(sales_agreement='A',buyer='B',property='P',allocation_date='2026-01-03')
        validate_allocation(x,a,[],50,50)
        with self.assertRaises(ValidationError): validate_allocation(x,a,[],50,49)
        with self.assertRaises(ValidationError): validate_allocation(x,a,[dict(x,status='Allocated')],50,50)
    def test_commission(self):
        self.assertEqual(commission(dict(commission_type='Percentage',commission_percent=5),100),5)
        with self.assertRaises(ValidationError): commission(dict(commission_type='Fixed Amount',commission_fixed_amount=101),100)
