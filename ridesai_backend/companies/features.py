"""
3-Country Regional Feature Gating (US, GB, PK) with Per-Company SuperAdmin Overrides.
"""

from typing import Any, Dict, Optional

FEATURE_KEYS = (
    "integrations_sheets_webhooks",
    "zero_wait_dispatch",
    "modular_addons",
    "developer_api_keys",
)

COUNTRY_DEFAULT_FEATURES: Dict[str, Dict[str, bool]] = {
    "US": {
        "integrations_sheets_webhooks": True,
        "zero_wait_dispatch": True,
        "modular_addons": True,
        "developer_api_keys": True,
    },
    "GB": {
        "integrations_sheets_webhooks": True,
        "zero_wait_dispatch": True,
        "modular_addons": True,
        "developer_api_keys": True,
    },
    "PK": {
        "integrations_sheets_webhooks": False,
        "zero_wait_dispatch": False,
        "modular_addons": False,
        "developer_api_keys": False,
    },
}


def normalize_country_code(country: Optional[str]) -> str:
    code = (country or "US").strip().upper()
    if code in COUNTRY_DEFAULT_FEATURES:
        return code
    return "US"


def get_company_feature_flags(company: Any) -> Dict[str, bool]:
    """
    Returns effective feature flags for a company by starting with its country defaults
    (US/GB enabled, PK core-only) and applying `company.feature_overrides`.
    """
    if not company:
        return dict(COUNTRY_DEFAULT_FEATURES["US"])

    code = normalize_country_code(getattr(company, "country", "US"))
    flags = dict(COUNTRY_DEFAULT_FEATURES[code])
    overrides = getattr(company, "feature_overrides", None)
    if isinstance(overrides, dict):
        for key in FEATURE_KEYS:
            if key in overrides and overrides[key] is not None:
                flags[key] = bool(overrides[key])
    return flags


def has_company_feature(company: Any, feature_key: str) -> bool:
    if feature_key not in FEATURE_KEYS:
        return False
    return bool(get_company_feature_flags(company).get(feature_key, False))
