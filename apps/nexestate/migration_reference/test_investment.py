import unittest
from investment.rules import *
class InvestmentTests(unittest.TestCase):
 def test_performance(self): self.assertEqual(performance(1000,500,100,20)['yield_percent'],8)
 def test_zero(self):
  with self.assertRaises(ValidationError): performance(0,500,100,20)
 def test_irr(self): self.assertAlmostEqual(float(irr([-100,110])),10)
 def test_irr_nonconventional(self):
  with self.assertRaises(ValidationError): irr([-100,200,-100])
 def test_portfolio(self):
  r=dict(property='P',valuation_date='2026-01-01',valuation_amount=100,valuer='V',evidence='E',currency='NGN')
  self.assertEqual(portfolio_value([r,dict(r,valuation_date='2026-02-01',valuation_amount=120)],'2026-02-02','NGN'),120)
  with self.assertRaises(ValidationError): portfolio_value([r,r],'2026-02-02','NGN')
 def test_case(self):
  with self.assertRaises(ValidationError): legal_case(dict(case_title='X',estate='E',case_type='Other',filed_date='2026-01-01',status='Resolved'))
 def test_notice(self):
  with self.assertRaises(ValidationError): notice(dict(recipient_name='X',legal_case='L',status='Issued',issued_date='2026-01-01'))
 def test_policy(self):
  p=dict(policy_number='P',insurer='I',estate='E',coverage_amount=100,premium_amount=5,start_date='2026-01-01',expiry_date='2026-12-31')
  self.assertEqual(policy(p,'2027-01-01'),'Expired')
  self.assertEqual(claim(dict(claim_date='2026-02-01',description='Damage',evidence='E',claim_amount=50),p),50)
  with self.assertRaises(ValidationError): claim(dict(claim_date='2026-02-01',description='Damage',evidence='E',claim_amount=50),p,60)
 def test_arrears(self):
  r=dict(reference='R',debtor='D',verified=True,amount=100,paid=20,due_date='2026-01-01')
  self.assertEqual(arrears([r],'2026-02-01','D')['31-60'],80)
  with self.assertRaises(ValidationError): arrears([r,r],'2026-02-01','D')
 def test_restructure(self):
  s=[dict(due_date='2026-01-01',amount=50),dict(due_date='2026-02-01',amount=50)]
  self.assertEqual(len(restructure(100,s,'A')),2)
  with self.assertRaises(ValidationError): restructure(101,s,'A')
