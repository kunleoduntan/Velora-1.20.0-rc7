import unittest
from decimal import Decimal as D
from utilities.rules import *
class UtilityTests(unittest.TestCase):
 def test_rounding(self): self.assertEqual(allocate('100',[{'property':k} for k in 'ABC'],'Equal Allocation'),{'A':D('33.34'),'B':D('33.33'),'C':D('33.33')})
 def test_area(self): self.assertEqual(allocate(100,[{'property':'A','area':1},{'property':'B','area':3}],'Area-based')['B'],75)
 def test_cancelled(self): self.assertEqual(allocate(100,[{'property':'A'},{'property':'B','docstatus':2}],'Equal Allocation'),{'A':100})
 def test_duplicate(self):
  with self.assertRaises(ValidationError): allocate(100,[{'property':'A'}]*2,'Equal Allocation')
 def test_zero(self):
  with self.assertRaises(ValidationError): allocate(100,[{'property':'A','area':0}],'Area-based')
 def test_budget(self): self.assertEqual(budget_total([{'category':'Water','budgeted_amount':50}]),50)
 def test_invoice(self):
  r=dict(property='P',estate='E',service_charge_budget='B',billing_period_from='2026-01-01',billing_period_to='2026-01-31',due_date='2026-02-01',amount=100)
  self.assertEqual(charge_invoice(r,[],20)['outstanding_amount'],80)
  with self.assertRaises(ValidationError): charge_invoice(r,[r])
 def test_reading(self):
  m=dict(status='Active',meter_number='M',last_reading=100,last_reading_date='2026-01-01')
  self.assertEqual(reading(m,100,125,'2026-02-01','Manual','photo'),25)
  with self.assertRaises(ValidationError): reading(m,100,99,'2026-02-01','Manual','photo')
 def test_flat(self): self.assertEqual(tariff_charge(20,dict(billing_model='Flat Rate',flat_rate_per_unit=5,fixed_charge=10,tax_percent=10))['total_amount'],121)
 def test_tier(self): self.assertEqual(tariff_charge(15,dict(billing_model='Tiered/Banded',bands=[dict(band_from=0,band_to=10,rate_per_unit=2),dict(band_from=10,band_to=None,rate_per_unit=3)]))['total_amount'],35)
 def test_gap(self):
  with self.assertRaises(ValidationError): tariff_charge(15,dict(billing_model='Tiered/Banded',bands=[dict(band_from=1,band_to=10,rate_per_unit=2)]))
 def test_bill_duplicate(self):
  with self.assertRaises(ValidationError): utility_bill(dict(status='Active',meter_number='M',utility_type='Water'),'R',5,dict(utility_type='Water'),[dict(meter_reading='R')])
 def test_fund(self):
  r=dict(estate='E',fund='F',reference='X',kind='Expense',verified=True,authority_reference='A',amount=20)
  self.assertEqual(reconcile('E','F',100,[r])['closing'],80)
  with self.assertRaises(ValidationError): reconcile('E','F',100,[r,r])
 def test_fund_unauthorized(self):
  with self.assertRaises(ValidationError): reconcile('E','F',0,[dict(estate='E',fund='F',reference='X',kind='Expense',verified=True,amount=20)])
