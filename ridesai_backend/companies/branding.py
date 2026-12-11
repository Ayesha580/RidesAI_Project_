"""
2-Tier Custom Branding Helpers & Validation.

Basic Identity (All Countries: US, GB, PK):
  - brand_display_name, brand_logo_url, brand_phone, brand_address

Full Custom Branding (UK & USA Only, or SuperAdmin override via custom_branding):
  - brand_primary_color, brand_accent_color, ai_assistant_name, widget_avatar_url,
    widget_welcome_text, receipt_header, receipt_footer, tax_id_label, social_links

Permanent Platform Attribution:
  - "Powered by Rides Technologies" is ALWAYS visible and locked across ALL countries.
"""

import re
from typing import Any, Dict

from companies.features import has_company_feature, normalize_country_code

POWERED_BY_TEXT = "Powered by Rides Technologies"
DEFAULT_PRIMARY_COLOR = "#ff77ff"
DEFAULT_ACCENT_COLOR = "#c026d3"

BASIC_BRANDING_FIELDS = frozenset({
    "brand_display_name",
    "brand_logo_url",
    "brand_phone",
    "brand_address",
})

ADVANCED_BRANDING_FIELDS = frozenset({
    "brand_favicon_url",
    "brand_primary_color",
    "brand_accent_color",
    "ai_assistant_name",
    "widget_avatar_url",
    "widget_welcome_text",
    "receipt_header",
    "receipt_footer",
    "tax_id_label",
    "social_links",
})

SOCIAL_LINK_KEYS = ("website", "instagram", "support")

_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{3}([0-9a-fA-F]{3})?$")


def is_valid_hex_color(value: Any) -> bool:
    if value is None or str(value).strip() == "":
        return True
    return bool(_HEX_COLOR_RE.match(str(value).strip()))


def normalize_hex_color(value: Any, fallback: str) -> str:
    raw = str(value or "").strip()
    if not raw:
        return fallback
    if _HEX_COLOR_RE.match(raw):
        return raw.lower()
    return fallback


def is_safe_url(value: Any) -> bool:
    raw = str(value or "").strip()
    if not raw:
        return True
    lower = raw.lower()
    return lower.startswith("https://") or lower.startswith("http://") or raw.startswith("/")


def normalize_web_url(value: Any) -> str:
    """Auto-prepend https:// when a user enters www.example.com or domain.com/path."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    lower = raw.lower()
    if lower.startswith("https://") or lower.startswith("http://") or raw.startswith("/"):
        return raw
    return f"https://{raw}"


def resolve_asset_url(url: str, request=None) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    if raw.startswith("/") and request is not None:
        return request.build_absolute_uri(raw)
    return raw


def sanitize_social_links(raw: Any, normalize_urls: bool = False) -> Dict[str, str]:
    if not isinstance(raw, dict):
        return {k: "" for k in SOCIAL_LINK_KEYS}
    cleaned: Dict[str, str] = {}
    for key in SOCIAL_LINK_KEYS:
        val = str(raw.get(key) or "").strip()[:400]
        if normalize_urls and key in ("website", "instagram") and val:
            val = normalize_web_url(val)[:400]
        cleaned[key] = val
    return cleaned


def serialize_company_branding(company: Any, request=None) -> Dict[str, Any]:
    """
    Return normalized 2-tier branding payload for a Company.
    Enforces full_branding_enabled gating on runtime branding attributes while
    always locking powered_by_text = "Powered by Rides Technologies" and powered_by_locked = True.
    """
    if not company:
        return {
            "brand_display_name": "Rides AI Store",
            "brand_logo_url": "",
            "brand_favicon_url": "",
            "brand_phone": "",
            "brand_address": "",
            "brand_primary_color": DEFAULT_PRIMARY_COLOR,
            "brand_accent_color": DEFAULT_ACCENT_COLOR,
            "ai_assistant_name": "",
            "widget_avatar_url": "",
            "widget_welcome_text": "",
            "receipt_header": "",
            "receipt_footer": "",
            "tax_id_label": "",
            "social_links": {k: "" for k in SOCIAL_LINK_KEYS},
            "full_branding_enabled": False,
            "country": "US",
            "powered_by_text": POWERED_BY_TEXT,
            "powered_by_locked": True,
        }

    country = normalize_country_code(getattr(company, "country", "US"))
    full_enabled = has_company_feature(company, "custom_branding")

    display_name = (getattr(company, "brand_display_name", "") or "").strip() or (getattr(company, "name", "") or "Rides AI Store")
    logo_url = resolve_asset_url(getattr(company, "brand_logo_url", ""), request=request)
    brand_phone = (getattr(company, "phone", "") or getattr(company, "agent_support_phone", "") or "").strip()
    brand_address = (getattr(company, "address", "") or "").strip()

    stored_receipt_header = (getattr(company, "receipt_header", "") or "").strip()
    stored_receipt_footer = (getattr(company, "receipt_footer", "") or "").strip()

    if full_enabled:
        favicon_url = resolve_asset_url(getattr(company, "brand_favicon_url", ""), request=request)
        primary_color = normalize_hex_color(getattr(company, "brand_primary_color", ""), DEFAULT_PRIMARY_COLOR)
        accent_color = normalize_hex_color(getattr(company, "brand_accent_color", ""), DEFAULT_ACCENT_COLOR)
        ai_assistant_name = (getattr(company, "ai_assistant_name", "") or "").strip()
        widget_avatar_url = resolve_asset_url(getattr(company, "widget_avatar_url", ""), request=request)
        widget_welcome_text = (getattr(company, "widget_welcome_text", "") or "").strip()
        receipt_header = stored_receipt_header
        receipt_footer = stored_receipt_footer
        tax_id_label = (getattr(company, "tax_id_label", "") or "").strip()
        social_links = sanitize_social_links(getattr(company, "social_links", None))
    else:
        favicon_url = ""
        primary_color = DEFAULT_PRIMARY_COLOR
        accent_color = DEFAULT_ACCENT_COLOR
        ai_assistant_name = ""
        widget_avatar_url = ""
        widget_welcome_text = ""
        receipt_header = stored_receipt_header
        receipt_footer = stored_receipt_footer
        tax_id_label = ""
        social_links = {k: "" for k in SOCIAL_LINK_KEYS}

    return {
        "brand_display_name": display_name,
        "brand_logo_url": logo_url,
        "brand_favicon_url": favicon_url,
        "brand_phone": brand_phone,
        "brand_address": brand_address,
        "brand_primary_color": primary_color,
        "brand_accent_color": accent_color,
        "ai_assistant_name": ai_assistant_name,
        "widget_avatar_url": widget_avatar_url,
        "widget_welcome_text": widget_welcome_text,
        "receipt_header": receipt_header,
        "receipt_footer": receipt_footer,
        "tax_id_label": tax_id_label,
        "social_links": social_links,
        "full_branding_enabled": full_enabled,
        "country": country,
        "powered_by_text": POWERED_BY_TEXT,
        "powered_by_locked": True,
    }
