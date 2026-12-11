"""
Thermal Receipt & KOT Formatter Module.
Standardizes Order and Company models into structured payloads for 80mm printing.
"""

from decimal import Decimal

from companies.branding import POWERED_BY_TEXT, serialize_company_branding

COUNTRY_CURRENCY_SYMBOLS = {
    "GB": "£",
    "US": "$",
    "PK": "Rs.",
}
LEGACY_DEFAULT_SYMBOLS = {"Rs.", "Rs", "PKR"}


def get_company_currency_symbol(company) -> str:
    """
    Resolve the thermal receipt currency symbol for a tenant based on company.country
    (GB -> "£", US -> "$", PK -> "Rs."), overriding legacy DB defaults ("Rs.") for
    non-PK tenants while preserving explicit non-legacy custom overrides (e.g. "AED").
    """
    country = str(getattr(company, "country", "") or "US").strip().upper()
    custom = str(getattr(company, "currency_symbol", "") or "").strip()
    if country in ("GB", "US"):
        if not custom or custom in LEGACY_DEFAULT_SYMBOLS:
            return COUNTRY_CURRENCY_SYMBOLS[country]
        return custom
    if country == "PK":
        return custom or "Rs."
    return custom or COUNTRY_CURRENCY_SYMBOLS.get(country, "$")


def format_receipt_amount(amount, currency_symbol: str) -> str:
    """Format an already-entered receipt amount with the tenant currency symbol (no FX)."""
    sym = (currency_symbol or "$").strip()
    val = float(amount or 0)
    if sym in ("£", "$", "€"):
        return f"{sym}{val:.2f}"
    return f"{sym} {val:.2f}"


def build_receipt_payload(order, company=None, slip_type="invoice"):
    """
    Builds a JSON-serializable dictionary for rendering receipts in the browser
    or constructing ESC/POS raw byte streams.
    
    :param order: operations.models.Order instance
    :param company: companies.models.Company instance (defaults to order.company)
    :param slip_type: "invoice" | "kot"
    """
    comp = company or getattr(order, "company", None)

    currency_symbol = get_company_currency_symbol(comp)
    branding = serialize_company_branding(comp)

    # Format business info (2-tier branding aware + permanently locked Powered by Rides Technologies)
    business_info = {
        "name": branding["brand_display_name"],
        "branding": "Owned by Rides Technologies",
        "powered_by_text": POWERED_BY_TEXT,
        "powered_by_locked": True,
        "logo_url": branding["brand_logo_url"],
        "phone": branding["brand_phone"],
        "address": branding["brand_address"],
        "tax_id_label": branding["tax_id_label"],
        "header": branding["receipt_header"] or "Owned by Rides Technologies",
        "footer": branding["receipt_footer"] or f"Thank you for your order! {POWERED_BY_TEXT}",
        "printer_name": getattr(comp, "printer_name", "SpeedX SP-200U") if comp else "SpeedX SP-200U",
        "currency_symbol": currency_symbol,
        "auto_print_kot": getattr(comp, "auto_print_kot", False) if comp else False,
        "auto_print_invoice": getattr(comp, "auto_print_invoice", False) if comp else False,
    }
    
    # Format order info
    notes_str = (order.notes or "").strip()
    rider = getattr(order, "assigned_rider", None)
    if not rider and hasattr(order, "delivery") and order.delivery:
        rider = order.delivery.rider
    rider_name = (rider.get_full_name() or rider.username) if rider else None
    rider_phone = (getattr(rider, "phone", "") or "") if rider else ""

    order_info = {
        "id": order.id,
        "order_number": order.order_number,
        "created_at": order.created_at.strftime("%Y-%m-%d %H:%M:%S") if order.created_at else "",
        "source": order.source,
        "status": order.status,
        "customer_name": order.customer_name or "Walk-in Customer",
        "customer_phone": order.customer_phone or "N/A",
        "delivery_address": order.delivery_address or "",
        "notes": notes_str,
        "has_notes": bool(notes_str),
        "assigned_rider_name": rider_name,
        "assigned_rider_phone": rider_phone,
    }
    
    # Format items
    items_list = []
    for item in order.items.all():
        qty = float(item.quantity) if isinstance(item.quantity, Decimal) else float(item.quantity or 0)
        unit_price = float(item.unit_price) if isinstance(item.unit_price, Decimal) else float(item.unit_price or 0)
        line_total = float(item.line_total) if isinstance(item.line_total, Decimal) else float(item.line_total or 0)
        items_list.append({
            "name": item.item_name,
            "quantity": qty,
            "unit_price": unit_price,
            "line_total": line_total,
            "formatted_line_total": format_receipt_amount(line_total, currency_symbol),
        })
        
    subtotal = float(order.subtotal or 0) if isinstance(order.subtotal, Decimal) else float(order.subtotal or 0)
    delivery_fee = float(order.delivery_fee or 0) if isinstance(order.delivery_fee, Decimal) else float(order.delivery_fee or 0)
    total = float(order.total or 0) if isinstance(order.total, Decimal) else float(order.total or 0)
    
    totals_info = {
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "total": total,
        "formatted_subtotal": format_receipt_amount(subtotal, currency_symbol),
        "formatted_delivery_fee": format_receipt_amount(delivery_fee, currency_symbol),
        "formatted_total": format_receipt_amount(total, currency_symbol),
    }
    
    return {
        "slip_type": slip_type,
        "slip_title": "TAX INVOICE / RECEIPT" if slip_type == "invoice" else "KITCHEN ORDER TICKET (KOT)",
        "currency_symbol": currency_symbol,
        "powered_by_text": POWERED_BY_TEXT,
        "powered_by_locked": True,
        "business": business_info,
        "order": order_info,
        "items": items_list,
        "totals": totals_info if slip_type == "invoice" else None,
    }
