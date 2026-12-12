import unittest
from operations.rules import *
class OperationsTests(unittest.TestCase):
 def setUp(self):
  self.f=dict(name='F',status='Operational'); self.b=dict(name='B',facility='F',available_from_time='08:00',available_to_time='18:00',max_duration_hours=3,rate_per_slot=100,deposit_required=50); self.r=dict(facility='F',booking_type='B',booked_by='T',booking_date='2026-12-06',start_time='10:00',end_time='12:00',status='Confirmed')
 def test_booking(self): self.assertEqual(booking(self.r,self.f,self.b,[],50)['duration_hours'],2)
 def test_overlap(self):
  with self.assertRaises(ValidationError): booking(self.r,self.f,self.b,[self.r],50)
 def test_cancelled_booking(self): self.assertEqual(booking(self.r,self.f,self.b,[dict(self.r,docstatus=2)],50)['duration_hours'],2)
 def test_deposit(self):
  with self.assertRaises(ValidationError): booking(self.r,self.f,self.b,[],0)
 def test_month_end(self): self.assertEqual(str(next_due('2026-01-31','Monthly')),'2026-02-28')
 def test_cost(self): self.assertEqual(work_order_cost(dict(property='P'),[dict(reference='M',verified=True,amount=100)],50)['total_cost'],150)
 def test_duplicate_cost(self):
  with self.assertRaises(ValidationError): work_order_cost(dict(property='P'),[dict(reference='M',verified=True,amount=100)]*2,50)
 def test_sla(self): self.assertEqual(sla_summary([dict(status='Open',sla_due_by='2026-12-05T12:00:00+01:00')],'2026-12-06T12:00:00+01:00')['open_overdue'],1)
 def test_pass(self): self.assertEqual(visitor_entry(dict(status='Active',visitor='V',property='P',valid_from='2026-12-06T08:00:00+01:00',valid_until='2026-12-06T18:00:00+01:00'),'V','P','2026-12-06T12:00:00+01:00')['status'],'Used')
 def test_blacklist(self):
  with self.assertRaises(ValidationError): vehicle_event(dict(name='V',plate_number='ABC',is_blacklisted=True),'Entry','2026-12-06T12:00:00+01:00')
 def test_complaint(self):
  with self.assertRaises(ValidationError): complaint(dict(property='P',category='C',description='D',is_anonymous=True,complainant_name='N'))
 def test_poll(self):
  p=dict(name='P',status='Active',start_date='2026-12-01',end_date='2026-12-10',options=[dict(option_text='Yes')]); self.assertTrue(poll_vote(p,'U','Yes','2026-12-06',[],True))
  with self.assertRaises(ValidationError): poll_vote(p,'U','Yes','2026-12-06',[dict(poll='P',respondent='U')],True)
