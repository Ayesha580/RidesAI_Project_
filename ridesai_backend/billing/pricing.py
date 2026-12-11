"""
Region-Wise Fixed Subscription Pricing Config (US, GB, PK) with Local Display Currencies.
All subscriptions remain fixed tiers billed strictly in USD via Polar checkout.
"""

from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional

from django.conf import settings

from companies.features import normalize_country_code
from companies.models import Plan

BILLING_CURRENCY = "USD"
BILLING_NOTE = "Prices shown in your local currency for convenience. All subscriptions are billed in USD ($)."

DEFAULT_FX_RATES: Dict[str, Dict[str, Any]] = {
    "US": {
        "country": "US",
        "country_display": "United States",
        "currency": "USD",
        "symbol": "$",
        "fx_rate": "1.0",
        "decimals": 2,
    },
    "GB": {
        "country": "GB",
        "country_display": "United Kingdom",
        "currency": "GBP",
        "symbol": "£",
        "fx_rate": "0.79",
        "decimals": 2,
    },
    "PK": {
        "country": "PK",
        "country_display": "Pakistan",
        "currency": "PKR",
        "symbol": "Rs.",
        "fx_rate": "278.0",
        "decimals": 0,
    },
}

DEFAULT_REGIONAL_TIERS: Dict[str, List[Dict[str, Any]]] = {
    "US": [
        {
            "key": "standard_monthly",
            "name": "Standard",
            "billing_cycle": "monthly",
            "usd_price": "90.86",
            "badge": "All-in-one plan",
            "description": "Complete AI operations, Google Sheets live sync, POS webhooks & voice agent.",
        },
        {
            "key": "standard_yearly",
            "name": "Standard",
            "billing_cycle": "yearly",
            "usd_price": "908.60",
            "badge": "2 months free",
            "description": "Annual subscription with priority onboarding & all regional add-ons included.",
        },
        {
            "key": "growth_monthly",
            "name": "Growth",
            "billing_cycle": "monthly",
            "usd_price": "149.00",
            "badge": "Multi-department",
            "description": "Designed for multi-department teams, high-volume dispatch, and assisted setup.",
        },
    ],
    "GB": [
        {
            "key": "standard_monthly",
            "name": "Standard",
            "billing_cycle": "monthly",
            "usd_price": "90.86",
            "badge": "All-in-one plan",
            "description": "Complete AI operations, Google Sheets live sync, POS webhooks & voice agent.",
        },
        {
            "key": "standard_yearly",
            "name": "Standard",
            "billing_cycle": "yearly",
            "usd_price": "908.60",
            "badge": "2 months free",
            "description": "Annual subscription with priority onboarding & all regional add-ons included.",
        },
        {
            "key": "growth_monthly",
            "name": "Growth",
            "billing_cycle": "monthly",
            "usd_price": "149.00",
            "badge": "Multi-department",
            "description": "Designed for multi-department teams, high-volume dispatch, and assisted setup.",
        },
    ],
    "PK": [
        {
            "key": "standard_monthly",
            "name": "Standard",
            "billing_cycle": "monthly",
            "usd_price": "35.00",
            "badge": "Core Business",
            "description": "AI WhatsApp & Web Voice Agent, POS/Orders, Inventory, Billing & Team Access.",
        },
        {
            "key": "standard_yearly",
            "name": "Standard",
            "billing_cycle": "yearly",
            "usd_price": "350.00",
            "badge": "2 months free",
            "description": "Annual core platform subscription for restaurants, clinics, pharmacies & stores.",
        },
        {
            "key": "growth_monthly",
            "name": "Growth",
            "billing_cycle": "monthly",
            "usd_price": "65.00",
            "badge": "High-Volume Core",
            "description": "Expanded monthly interaction capacity & multi-branch staff management.",
        },
    ],
}

CORE_INCLUDED_FEATURES: List[str] = [
    "AI Voice & Chat Agent",
    "Multi-Vertical Dashboard & Orders/POS",
    "Customer & Staff Management",
    "Inventory & Reports",
    "WhatsApp & Web Widget",
    "3-day billing grace period",
]

EXPANSION_INCLUDED_FEATURES: List[str] = [
    "Google Sheets Live Auto-Sync",
    "Multi-Department POS/ERP Webhooks",
    "Zero-Wait Cross-Department Dispatch & Voice Order Edit",
    "Modular CRM & EMS Add-Ons (VIP Tags, Follow-Ups, Staff Shifts & Analytics)",
    "Assisted Custom Software Integration Setup (included in fixed plan, configured by Rides AI team)",
]

REGIONAL_INCLUDED_FEATURES: Dict[str, List[str]] = {
    "PK": list(CORE_INCLUDED_FEATURES),
    "US": list(CORE_INCLUDED_FEATURES) + list(EXPANSION_INCLUDED_FEATURES),
    "GB": list(CORE_INCLUDED_FEATURES) + list(EXPANSION_INCLUDED_FEATURES),
}


def get_fx_config(country_code: Optional[str]) -> Dict[str, Any]:
    code = normalize_country_code(country_code)
    overrides = getattr(settings, "RIDESAI_FX_RATES", None)
    base = dict(DEFAULT_FX_RATES[code])
    if isinstance(overrides, dict) and isinstance(overrides.get(code), dict):
        base.update(overrides[code])
    return base


def _format_local_price(usd_amount: Decimal, fx: Dict[str, Any]) -> Dict[str, Any]:
    rate = Decimal(str(fx.get("fx_rate", "1.0")))
    decimals = int(fx.get("decimals", 2))
    quant = Decimal("1") if decimals == 0 else Decimal("1." + ("0" * decimals))
    converted = (usd_amount * rate).quantize(quant, rounding=ROUND_HALF_UP)
    symbol = fx.get("symbol", "$")

    if decimals == 0:
        formatted_num = f"{int(converted):,}"
        display_val = int(converted)
    else:
        formatted_num = f"{converted:,.{decimals}f}"
        display_val = float(converted)

    if symbol.endswith("."):
        formatted = f"{symbol} {formatted_num}"
    else:
        formatted = f"{symbol}{formatted_num}"

    return {
        "display_price": display_val,
        "display_price_formatted": formatted,
    }


def build_pricing_config(country_code: Optional[str] = "US") -> Dict[str, Any]:
    """
    Returns region-wise fixed subscription tiers, USD billing prices, and
    converted local display prices for convenience (billing remains strictly USD).
    """
    code = normalize_country_code(country_code)
    fx = get_fx_config(code)

    tier_overrides = getattr(settings, "RIDESAI_REGIONAL_PRICING", None)
    if isinstance(tier_overrides, dict) and isinstance(tier_overrides.get(code), list):
        raw_tiers = tier_overrides[code]
    else:
        raw_tiers = DEFAULT_REGIONAL_TIERS[code]

    db_plans = {}
    for p in Plan.objects.filter(is_active=True).order_by("id"):
        db_plans[(p.name.strip().lower(), p.billing_cycle.strip().lower())] = p

    polar_products = getattr(settings, "POLAR_PRODUCTS", {}) or {}
    default_included = list(REGIONAL_INCLUDED_FEATURES.get(code, CORE_INCLUDED_FEATURES))

    plans_out: List[Dict[str, Any]] = []
    for tier in raw_tiers:
        t_name = str(tier["name"]).strip()
        t_cycle = str(tier["billing_cycle"]).strip().lower()
        usd_dec = Decimal(str(tier["usd_price"]))
        matched_plan = db_plans.get((t_name.lower(), t_cycle))
        polar_id = ""
        if matched_plan and matched_plan.polar_product_id:
            polar_id = matched_plan.polar_product_id
        elif isinstance(polar_products.get(t_name), dict):
            polar_id = str(polar_products[t_name].get(t_cycle) or "")

        conv = _format_local_price(usd_dec, fx)
        tier_features = tier.get("included_features")
        included_list = list(tier_features) if isinstance(tier_features, list) else list(default_included)
        plans_out.append({
            "key": tier["key"],
            "plan_id": matched_plan.id if matched_plan else None,
            "polar_product_id": polar_id,
            "name": t_name,
            "billing_cycle": t_cycle,
            "badge": tier.get("badge", ""),
            "description": tier.get("description", ""),
            "usd_price": float(usd_dec),
            "usd_price_formatted": f"${usd_dec:,.2f}",
            "display_currency": fx["currency"],
            "display_symbol": fx["symbol"],
            "display_price": conv["display_price"],
            "display_price_formatted": conv["display_price_formatted"],
            "billing_currency": BILLING_CURRENCY,
            "included_features": included_list,
        })

    supported_regions = []
    for c_code in ("US", "GB", "PK"):
        c_fx = get_fx_config(c_code)
        supported_regions.append({
            "country": c_code,
            "country_display": c_fx["country_display"],
            "currency": c_fx["currency"],
            "symbol": c_fx["symbol"],
            "fx_rate": float(c_fx["fx_rate"]),
        })

    return {
        "country": code,
        "country_display": fx["country_display"],
        "pricing_model": "fixed",
        "billing_currency": BILLING_CURRENCY,
        "billing_note": BILLING_NOTE,
        "included_features": default_included,
        "display_currency": {
            "code": fx["currency"],
            "symbol": fx["symbol"],
            "fx_rate": float(fx["fx_rate"]),
            "decimals": int(fx["decimals"]),
        },
        "supported_regions": supported_regions,
        "plans": plans_out,
    }
