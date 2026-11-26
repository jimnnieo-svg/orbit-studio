"""Money calculations in whole KRW (no floating-point currency storage)."""
from decimal import Decimal, ROUND_HALF_UP


def won(value):
    return int(Decimal(str(value)).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def sale_financials(*, qty, unit_price, purchase_unit=0, inbound_unit=0,
                    packaging_unit=0, fee_rate=0, discount=0,
                    shipping_actual=0, shipping_charged=0):
    if qty < 1:
        raise ValueError('qty must be >= 1')
    for value in [unit_price, purchase_unit, inbound_unit, packaging_unit, fee_rate,
                  discount, shipping_actual, shipping_charged]:
        if value < 0:
            raise ValueError('costs and values may not be negative')
    gross_items = unit_price * qty
    if discount > gross_items:
        raise ValueError('discount must not exceed item revenue')
    net_items = gross_items - discount
    revenue = net_items + shipping_charged
    acquisition_cost = qty * (purchase_unit + inbound_unit)
    packaging_cost = qty * packaging_unit
    marketplace_fee = won(Decimal(net_items) * Decimal(str(fee_rate)) / 100)
    total_costs = acquisition_cost + packaging_cost + shipping_actual + marketplace_fee
    profit = revenue - total_costs
    margin_pct = round(profit / revenue * 100, 2) if revenue else 0.0
    return {
        'revenue': revenue,
        'acquisition_cost': acquisition_cost,
        'packaging_cost': packaging_cost,
        'marketplace_fee': marketplace_fee,
        'shipping_actual': shipping_actual,
        'shipping_charged': shipping_charged,
        'total_cost': total_costs,
        'profit': profit,
        'margin_pct': margin_pct,
    }


def estimated_unit(product):
    return sale_financials(qty=1,
       unit_price=int(product.get('sale_price') or 0),
       purchase_unit=int(product.get('purchase_cost') or 0),
       inbound_unit=int(product.get('inbound_shipping_unit') or 0),
       packaging_unit=int(product.get('packaging_cost') or 0),
       fee_rate=float(product.get('fee_rate') or 0),
       shipping_actual=int(product.get('shipping_cost_estimate') or 0),
       shipping_charged=int(product.get('shipping_charged_estimate') or 0))
