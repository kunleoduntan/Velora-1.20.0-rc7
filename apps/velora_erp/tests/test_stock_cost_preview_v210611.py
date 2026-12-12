from datetime import date
from decimal import Decimal
import pytest
import velora
from velora import get_doc,new_doc
from velora.exceptions import ValidationError, PermissionDenied
from velora.permissions import session_as,Session
from velora_erp.finance.calculation_preview import preview
from velora_erp.finance.inventory.ledger import get_stock_balance
from test_inventory_v012 import setup_inventory


def test_fifo_cost_preview_matches_posting_and_is_read_only(tmp_path):
    item,wh,inventory,grni,cogs,gain,loss=setup_inventory(tmp_path)
    try:
        item.valuation_method='FIFO'; item.save(ignore_permissions=True)
        for q,r in [(5,100),(5,200)]:
            d=new_doc('Stock Entry',stock_entry_type='Material Receipt',posting_date=date.today(),warehouse=wh.name,lines=[{'item_code':item.name,'quantity':q,'basic_rate':r}]).insert(ignore_permissions=True)
            d.submit(ignore_permissions=True)
        body={'stock_entry_type':'Material Issue','posting_date':str(date.today()),'warehouse':wh.name,'lines':[{'item_code':item.name,'quantity':7,'expense_account':cogs.name}]}
        before=get_stock_balance(item.name,wh.name)
        r=preview('stock-entry-cost',body)
        assert r['total_value']==Decimal('900.00')
        assert r['rows'][0]['valuation_method']=='FIFO'
        assert get_stock_balance(item.name,wh.name)==before
        with pytest.raises(ValidationError,match='Combine repeated'):
            preview('stock-entry-cost',{**body,'lines':body['lines']*2})
        with pytest.raises(ValidationError,match='Insufficient'):
            preview('stock-entry-cost',{**body,'lines':[{'item_code':item.name,'quantity':11}]})
        with session_as(Session('no-access',frozenset())):
            with pytest.raises(PermissionDenied): preview('stock-entry-cost',body)
        issued=new_doc('Stock Entry',**body).insert(ignore_permissions=True)
        issued.submit(ignore_permissions=True)
        assert Decimal(str(get_doc('Stock Entry',issued.name).total_value))==r['total_value']
        assert get_stock_balance(item.name,wh.name)['qty']==3
    finally: velora.shutdown()
