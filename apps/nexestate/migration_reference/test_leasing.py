import unittest
from leasing.rules import *
class LeasingTests(unittest.TestCase):
 def setUp(self): self.r=dict(name='L1',tenant='T',property='P',landlord='O',lease_start_date='2026-01-01',lease_end_date='2026-12-31',rent_amount=100,billing_cycle='Monthly',status='Active')
 def test_landlord(self):
  with self.assertRaises(ValidationError): landlord(dict(landlord_name='A',landlord_type='Individual',status='Active',management_fee_percent=101))
 def test_application(self):
  with self.assertRaises(ValidationError): application(dict(applicant_name='T',property='P',email='x',application_date='2026-01-01',status='Approved'))
 def test_overlap(self):
  with self.assertRaises(ValidationError): lease(self.r,[dict(self.r,name='L2')])
 def test_cancelled(self): self.assertEqual(lease(self.r,[dict(self.r,name='L2',docstatus=2)]),self.r)
 def test_schedule(self): self.assertEqual(sum(x['amount'] for x in schedule(self.r)),1200)
 def test_partial(self):
  with self.assertRaises(ValidationError): schedule(dict(self.r,lease_end_date='2026-12-15'))
 def test_escalation(self): self.assertEqual(escalated_rent(100,dict(escalation_type='Percentage',escalation_percent=10)),110)
 def test_invoice(self): self.assertEqual(invoice(dict(name='S',amount=100),[],5,10,50)['outstanding_amount'],45)
 def test_duplicate(self):
  with self.assertRaises(ValidationError): invoice(dict(name='S',amount=100),[dict(rent_schedule='S')])
 def test_deposit(self):
  self.assertEqual(deposit_balance(100,20,30),50)
  with self.assertRaises(ValidationError): deposit_balance(100,80,30)
 def test_settlement(self):
  r=dict(reference='R',landlord='O',verified=True,amount=5000000); d=dict(reference='D',landlord='O',verified=True,amount=700000,authority_reference='A')
  self.assertEqual(settlement('O',[r],[d])['net_payable'],4300000)
  with self.assertRaises(ValidationError): settlement('O',[r,r],[])
 def test_authority(self):
  with self.assertRaises(ValidationError): settlement('O',[],[dict(reference='D',landlord='O',verified=True,amount=10)])
