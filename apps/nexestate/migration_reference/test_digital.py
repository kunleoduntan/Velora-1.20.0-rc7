import unittest
from digital.rules import *
class DigitalTests(unittest.TestCase):
 def setUp(self):
  self.p=dict(user='U',database='D',active=True)
  self.g=dict(user='U',database='D',active=True,estate='E',record_id='R',kind='owner_statement',role='landlord',start='2026-01-01',end='2026-12-31')
  self.r=dict(database='D',estate='E',id='R',kind='owner_statement')
 def allowed(self,g=None,r=None,p=None): return portal_allowed(p or self.p,g or self.g,r or self.r,'2026-06-01')
 def test_allow(self): self.assertTrue(self.allowed())
 def test_cross_database(self): self.assertFalse(self.allowed(r=dict(self.r,database='X')))
 def test_cross_estate(self): self.assertFalse(self.allowed(r=dict(self.r,estate='X')))
 def test_cross_record(self): self.assertFalse(self.allowed(r=dict(self.r,id='X')))
 def test_role(self): self.assertFalse(self.allowed(g=dict(self.g,role='tenant')))
 def test_expiry(self): self.assertFalse(self.allowed(g=dict(self.g,end='2026-01-02')))
 def test_cancelled(self): self.assertFalse(self.allowed(r=dict(self.r,docstatus=2)))
 def test_inactive(self): self.assertFalse(self.allowed(p=dict(self.p,active=False)))
 def test_due(self):
  r=dict(database='D',kind='lease',reference='L',due_date='2026-01-01',owner='U',owner_active=True)
  a=due_notifications([r,r],'2026-02-01'); self.assertEqual(len(a),1)
  self.assertEqual(due_notifications([r],'2026-02-01',[a[0]['key']]),[])
 def test_skip(self):
  r=dict(database='D',kind='lease',reference='L',due_date='2026-03-01',owner='U',owner_active=True)
  self.assertEqual(due_notifications([r,dict(r,due_date='2026-01-01',owner_active=False),dict(r,due_date='2026-01-01',docstatus=2)],'2026-02-01'),[])
 def test_retry(self):
  self.assertEqual(retry_delay(3),240); self.assertIsNone(retry_delay(5)); self.assertEqual(retry_delay(4,base=1000),3600)
 def test_telemetry(self):
  r=dict(verified=True,meter='M',reference='R',consumption=150)
  self.assertTrue(telemetry_alert(r,100,50)['alert']); self.assertFalse(telemetry_alert(r,100,60)['alert'])
  with self.assertRaises(ValidationError): telemetry_alert(dict(r,verified=False),100,50)
