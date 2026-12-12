"""
3-Country Regional Feature Gating (US, GB, PK) with Per-Company SuperAdmin Overrides.
"""

from typing import Any, Dict, Optional

FEATURE_KEYS = (
    "integrations_sheets_webhooks",
    "zero_wait_dispatch",
    "modular_addons",
    "crm_addon",
    "ems_addon",
    "developer_api_keys",
    "developer_api",
    "custom_branding",
    "enterprise_copilot",
)

COUNTRY_DEFAULT_FEATURES: Dict[str, Dict[str, bool]] = {
    "US": {
        "integrations_sheets_webhooks": True,
        "zero_wait_dispatch": True,
        "modular_addons": True,
        "crm_addon": True,
        "ems_addon": True,
        "developer_api_keys": True,
        "developer_api": True,
        "custom_branding": True,
        "enterprise_copilot": False,
    },
    "GB": {
        "integrations_sheets_webhooks": True,
        "zero_wait_dispatch": True,
        "modular_addons": True,
        "crm_addon": True,
        "ems_addon": True,
        "developer_api_keys": True,
        "developer_api": True,
        "custom_branding": True,
        "enterprise_copilot": False,
    },
    "PK": {
        "integrations_sheets_webhooks": False,
        "zero_wait_dispatch": False,
        "modular_addons": False,
        "crm_addon": False,
        "ems_addon": False,
        "developer_api_keys": False,
        "developer_api": False,
        "custom_branding": False,
        "enterprise_copilot": False,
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

    `enterprise_copilot` is strictly gated: only enabled when `country in ("US", "GB")`
    AND (`company.is_large_client` is True or explicitly enabled via SuperAdmin override).
    Pakistan (PK) tenants can never obtain `enterprise_copilot`.
    """
    if not company:
        return dict(COUNTRY_DEFAULT_FEATURES["US"])

    code = normalize_country_code(getattr(company, "country", "US"))
    flags = dict(COUNTRY_DEFAULT_FEATURES[code])
    if code in ("US", "GB"):
        flags["enterprise_copilot"] = bool(getattr(company, "is_large_client", False))

    overrides = getattr(company, "feature_overrides", None)
    if isinstance(overrides, dict):
        if "modular_addons" in overrides and overrides["modular_addons"] is not None:
            mod_val = bool(overrides["modular_addons"])
            flags["crm_addon"] = mod_val
            flags["ems_addon"] = mod_val
        if "developer_api_keys" in overrides and overrides["developer_api_keys"] is not None:
            flags["developer_api"] = bool(overrides["developer_api_keys"])
        elif "developer_api" in overrides and overrides["developer_api"] is not None:
            flags["developer_api_keys"] = bool(overrides["developer_api"])
        for key in FEATURE_KEYS:
            if key in overrides and overrides[key] is not None:
                flags[key] = bool(overrides[key])

    if code not in ("US", "GB"):
        flags["enterprise_copilot"] = False
    return flags


def has_company_feature(company: Any, feature_key: str) -> bool:
    if feature_key not in FEATURE_KEYS:
        return False
    return bool(get_company_feature_flags(company).get(feature_key, False))


def has_enterprise_copilot_access(company: Any) -> bool:
    if not company:
        return False
    code = normalize_country_code(getattr(company, "country", "US"))
    if code not in ("US", "GB"):
        return False
    return bool(get_company_feature_flags(company).get("enterprise_copilot", False))
