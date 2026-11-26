from app.calc import sale_financials,estimated_unit
import pytest

def test_sale_all_costs_and_margin():
    r=sale_financials(qty=2,unit_price=3000,purchase_unit=900,inbound_unit=120,
                     packaging_unit=100,fee_rate=3.5,discount=500,shipping_actual=2000,shipping_charged=3000)
    assert r['revenue']==8500
    assert r['marketplace_fee']==193
    assert r['acquisition_cost']==2040
    assert r['packaging_cost']==200
    assert r['total_cost']==4433
    assert r['profit']==4067
    assert r['margin_pct']==47.85

def test_invalid_discount():
    with pytest.raises(ValueError): sale_financials(qty=1,unit_price=1000,discount=1001)


def test_no_invented_costs():
    r=estimated_unit({'sale_price':3000,'purchase_cost':1200})
    assert r['profit']==1800
