import unittest
from portfolio.rules import *
class TestPortfolio(unittest.TestCase):
    def test_hierarchy(self):
        r={'property_id':'P1','estate':'E1','building':'B1','floor':'F1'}
        db={('Estate Building','B1'):{'estate':'E1'},('Estate Floor','F1'):{'building':'B1'}}
        self.assertEqual(validate_property(r,lambda t,n:db.get((t,n))),r)
        with self.assertRaises(ValidationError): validate_property(dict(r,estate='E2'),lambda t,n:db.get((t,n)))
    def test_periods(self):
        with self.assertRaises(ValidationError): validate_periods([{'from_date':'2026-01-01'},{'from_date':'2026-02-01'}])
        self.assertEqual(len(validate_periods([{'from_date':'2026-01-01','to_date':'2026-01-31'},{'from_date':'2026-02-01'}])),2)
    def test_valuation(self):
        rows=[{'valuation_date':'2026-01-01','valuation_amount':'123.45','valuer':'V'},{'valuation_date':'2027-01-01','valuation_amount':200,'valuer':'V'}]
        self.assertEqual(latest_valuation(rows,'2026-12-06')['current_valuation'],Decimal('123.45'))
        with self.assertRaises(ValidationError): latest_valuation(rows+[rows[0]],'2026-12-06')
    def test_title(self):
        self.assertEqual(title_review([{'document_type':'Deed','attachment':'A','expiry_date':'2026-12-01'}],'2026-12-06')[0]['status'],'Expired')
    def test_progress(self):
        self.assertEqual(development_progress([{'weight':60,'progress_percent':100,'evidence_reference':'A'},{'weight':40,'progress_percent':50,'evidence_reference':'B'}]),80)
        with self.assertRaises(ValidationError): development_progress([{'weight':100,'progress_percent':10}])
    def test_handover(self):
        with self.assertRaises(ValidationError): validate_handover({'property':'P'})
        self.assertEqual(validate_handover(dict(property='P',recipient='R',inspection_reference='I',handover_date='2026-12-06',acceptance_reference='A'))['property'],'P')
    def test_summary(self):
        self.assertEqual(portfolio_summary([{'property_id':'P','status':'Vacant'},{'property_id':'Q','status':'Occupied','docstatus':2}])['total'],1)
    def test_amount(self):
        for v in ('NaN','Infinity',-1,'bad'):
            with self.assertRaises(ValidationError): amount(v)
if __name__=='__main__': unittest.main()
