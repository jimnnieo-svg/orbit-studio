"""Regression: alphanumeric IDs containing e are not scientific notation."""
import pytest
from app.orders import normalize, FIELDS

def test_alphanumeric_order_ids_preserved():
    row=dict(order_id='SIM-12e34-a',line_id='1',sku='SKU-12E34',qty='1',unit_price='3000',fee_rate='3',status='paid')
    assert normalize(row,{k:k for k in FIELDS},'가상')['order_id']=='SIM-12e34-a'
    for invalid in ['1e12','1.23E+15','123E-5']:
        with pytest.raises(ValueError):
            normalize({**row,'order_id':invalid},{k:k for k in FIELDS},'가상')
