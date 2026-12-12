import unittest
from decimal import Decimal
from reporting.rules import *
class ReportingTests(unittest.TestCase):
    def setUp(self):
        self.args=({'E'},'2026-01-01','2026-12-31')
        self.r=dict(reference='A',estate='E',date='2026-06-01',status='Occupied',currency='NGN',verified=True,kind='rent',billed=100,paid=40,budget=100,actual=70,category='Power')
    def test_scope(self): self.assertEqual(len(selected([self.r,dict(self.r,estate='F')],*self.args)),1)
    def test_cancelled(self): self.assertEqual(selected([dict(self.r,docstatus=2)],*self.args),[])
    def test_date(self): self.assertEqual(selected([dict(self.r,date='2025-01-01')],*self.args),[])
    def test_duplicate(self):
        with self.assertRaises(ValidationError): selected([self.r,self.r],*self.args)
    def test_status(self): self.assertEqual(status_summary([self.r],*self.args),{'Occupied':1})
    def test_collection(self): self.assertEqual(collection_report([self.r],*self.args,'NGN')[('E','rent')]['outstanding'],60)
    def test_currency(self):
        with self.assertRaises(ValidationError): collection_report([self.r],*self.args,'USD')
    def test_overpayment(self):
        with self.assertRaises(ValidationError): collection_report([dict(self.r,paid=101)],*self.args,'NGN')
    def test_budget(self): self.assertEqual(budget_report([self.r],*self.args,'NGN')[('E','Power')]['variance'],30)
    def test_occupancy(self): self.assertEqual(occupancy([self.r,dict(self.r,reference='B',status='Vacant')],*self.args)['E']['occupancy_percent'],50)
    def test_columns(self): self.assertEqual(visible_columns([{'a':0,'b':None}],['a','b','c'],['c']),['a','c'])
    def test_empty_scope(self):
        with self.assertRaises(ValidationError): selected([self.r],set(),'2026-01-01','2026-12-31')
