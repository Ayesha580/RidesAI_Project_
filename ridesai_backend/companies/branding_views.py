import os
import uuid
from pathlib import Path

from django.conf import settings
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.permissions import IsCompanyPaymentActive
from companies.branding import (
    ADVANCED_BRANDING_FIELDS,
    DEFAULT_ACCENT_COLOR,
    DEFAULT_PRIMARY_COLOR,
    SOCIAL_LINK_KEYS,
    is_safe_url,
    is_valid_hex_color,
    normalize_hex_color,
    sanitize_social_links,
    serialize_company_branding,
)
from companies.features import has_company_feature
from companies.models import Company

MAX_BRAND_UPLOAD_BYTES = 2 * 1024 * 1024  # 2 MB
BASE64_UPLOAD_HINT = (
    "Please upload the image file using the Upload button instead of pasting a base64 image string."
)

ASSET_FIELD_MAP = {
    "logo": "brand_logo_url",
    "favicon": "brand_favicon_url",
    "widget_avatar": "widget_avatar_url",
}

ASSET_ADVANCED_SET = frozenset({"favicon", "widget_avatar"})

BASE_IMAGE_MIMES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
}

FAVICON_IMAGE_MIMES = {
    **BASE_IMAGE_MIMES,
    "image/x-icon": ".ico",
    "image/vnd.microsoft.icon": ".ico",
}

ALLOWED_EXTS_STANDARD = {".png", ".jpg", ".jpeg", ".webp"}
ALLOWED_EXTS_FAVICON = {".png", ".jpg", ".jpeg", ".webp", ".ico"}


def _resolve_branding_company(request):
    user = request.user
    is_super = bool(
        getattr(user, "is_superuser", False)
        or getattr(user, "role", "") == User.ROLE_SUPERADMIN
    )
    if is_super:
        cid = request.query_params.get("company_id") or request.data.get("company_id")
        if cid:
            return get_object_or_404(Company, pk=cid), is_super, None
    company = getattr(user, "company", None)
    if not company:
        return None, is_super, Response(
            {"detail": "No company linked to this account."},
            status=status.HTTP_403_FORBIDDEN,
        )
    if not is_super and getattr(user, "role", "") != User.ROLE_OWNER:
        return None, is_super, Response(
            {"detail": "Only business owners can manage branding settings."},
            status=status.HTTP_403_FORBIDDEN,
        )
    return company, is_super, None


class CompanyBrandingAPIView(APIView):
    """
    GET /api/companies/branding/
    PATCH /api/companies/branding/
    2-tier custom branding endpoint with strict PK vs UK/USA country gating
    and permanently locked "Powered by Rides Technologies" attribution.
    """

    permission_classes = [IsAuthenticated, IsCompanyPaymentActive]

    def get(self, request):
        company, _, err = _resolve_branding_company(request)
        if err:
            return err
        return Response(serialize_company_branding(company, request=request))

    def patch(self, request):
        company, is_super, err = _resolve_branding_company(request)
        if err:
            return err

        data = request.data if isinstance(request.data, dict) else {}
        full_allowed = bool(is_super or has_company_feature(company, "custom_branding"))

        attempted_advanced = [
            field for field in ADVANCED_BRANDING_FIELDS if field in data
        ]
        if attempted_advanced and not full_allowed:
            return Response(
                {
                    "detail": "Full custom branding is available on UK & USA regional plans. Contact Rides AI support to unlock.",
                    "code": "feature_not_enabled",
                    "blocked_fields": sorted(attempted_advanced),
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        update_fields = []

        # Basic Identity (all countries)
        if "brand_display_name" in data:
            company.brand_display_name = str(data.get("brand_display_name") or "").strip()[:200]
            update_fields.append("brand_display_name")

        if "brand_logo_url" in data:
            logo_url = str(data.get("brand_logo_url") or "").strip()
            if logo_url.lower().startswith("data:"):
                return Response(
                    {"detail": BASE64_UPLOAD_HINT},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            if not is_safe_url(logo_url):
                return Response(
                    {"detail": "brand_logo_url must start with http://, https://, or /."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            company.brand_logo_url = logo_url[:1000]
            update_fields.append("brand_logo_url")

        if "brand_phone" in data:
            company.phone = str(data.get("brand_phone") or "").strip()[:30]
            update_fields.append("phone")

        if "brand_address" in data:
            company.address = str(data.get("brand_address") or "").strip()
            update_fields.append("address")

        # Advanced Branding (UK/USA or SuperAdmin override)
        if full_allowed:
            if "brand_favicon_url" in data:
                fav_url = str(data.get("brand_favicon_url") or "").strip()
                if fav_url.lower().startswith("data:"):
                    return Response(
                        {"detail": BASE64_UPLOAD_HINT},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                if not is_safe_url(fav_url):
                    return Response(
                        {"detail": "brand_favicon_url must start with http://, https://, or /."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                company.brand_favicon_url = fav_url[:1000]
                update_fields.append("brand_favicon_url")

            if "brand_primary_color" in data:
                val = data.get("brand_primary_color")
                if not is_valid_hex_color(val):
                    return Response(
                        {"detail": "brand_primary_color must be a valid hex color (e.g. #ff77ff)."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                company.brand_primary_color = normalize_hex_color(val, DEFAULT_PRIMARY_COLOR)
                update_fields.append("brand_primary_color")

            if "brand_accent_color" in data:
                val = data.get("brand_accent_color")
                if not is_valid_hex_color(val):
                    return Response(
                        {"detail": "brand_accent_color must be a valid hex color (e.g. #c026d3)."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                company.brand_accent_color = normalize_hex_color(val, DEFAULT_ACCENT_COLOR)
                update_fields.append("brand_accent_color")

            if "ai_assistant_name" in data:
                company.ai_assistant_name = str(data.get("ai_assistant_name") or "").strip()[:120]
                update_fields.append("ai_assistant_name")

            if "widget_avatar_url" in data:
                av = str(data.get("widget_avatar_url") or "").strip()
                if av.lower().startswith("data:"):
                    return Response(
                        {"detail": BASE64_UPLOAD_HINT},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                if not is_safe_url(av):
                    return Response(
                        {"detail": "widget_avatar_url must start with http://, https://, or /."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                company.widget_avatar_url = av[:1000]
                update_fields.append("widget_avatar_url")

            if "widget_welcome_text" in data:
                company.widget_welcome_text = str(data.get("widget_welcome_text") or "").strip()[:280]
                update_fields.append("widget_welcome_text")

            if "receipt_header" in data:
                company.receipt_header = str(data.get("receipt_header") or "").strip()[:255]
                update_fields.append("receipt_header")

            if "receipt_footer" in data:
                company.receipt_footer = str(data.get("receipt_footer") or "").strip()[:255]
                update_fields.append("receipt_footer")

            if "tax_id_label" in data:
                company.tax_id_label = str(data.get("tax_id_label") or "").strip()[:120]
                update_fields.append("tax_id_label")

            if "social_links" in data:
                raw_links = data.get("social_links")
                if raw_links is not None and not isinstance(raw_links, dict):
                    return Response(
                        {"detail": "social_links must be a JSON object."},
                        status=status.HTTP_400_BAD_REQUEST,
                    )
                cleaned_links = sanitize_social_links(raw_links or {}, normalize_urls=True)
                for key in SOCIAL_LINK_KEYS:
                    val = cleaned_links.get(key, "")
                    if val and key != "support" and not is_safe_url(val):
                        return Response(
                            {"detail": f"social_links.{key} must start with http:// or https://."},
                            status=status.HTTP_400_BAD_REQUEST,
                        )
                company.social_links = cleaned_links
                update_fields.append("social_links")

        if update_fields:
            company.save(update_fields=list(dict.fromkeys(update_fields)))

        return Response(serialize_company_branding(company, request=request))


class CompanyBrandingUploadAPIView(APIView):
    """
    POST /api/companies/branding/upload/
    Multipart image upload for company branding assets:
      - asset_type: "logo" (all countries) | "favicon" | "widget_avatar" (UK/USA only)
      - file: PNG, JPG/JPEG, WEBP (and ICO for favicon), max 2 MB
    """

    permission_classes = [IsAuthenticated, IsCompanyPaymentActive]
    parser_classes = [MultiPartParser, FormParser]

    def post(self, request):
        company, is_super, err = _resolve_branding_company(request)
        if err:
            return err

        asset_type = str(request.data.get("asset_type") or "").strip().lower()
        if asset_type not in ASSET_FIELD_MAP:
            return Response(
                {"detail": "asset_type must be one of: logo, favicon, widget_avatar."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        full_allowed = bool(is_super or has_company_feature(company, "custom_branding"))
        if asset_type in ASSET_ADVANCED_SET and not full_allowed:
            return Response(
                {
                    "detail": "Favicon and custom widget avatar uploads are available on UK & USA regional plans.",
                    "code": "feature_not_enabled",
                    "blocked_fields": [ASSET_FIELD_MAP[asset_type]],
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        uploaded = request.FILES.get("file")
        if not uploaded:
            return Response(
                {"detail": "No image file provided."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if uploaded.size > MAX_BRAND_UPLOAD_BYTES:
            return Response(
                {"detail": "Image file size must be 2 MB or smaller."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        content_type = str(getattr(uploaded, "content_type", "") or "").split(";")[0].strip().lower()
        orig_ext = os.path.splitext(str(getattr(uploaded, "name", "") or ""))[1].lower()
        allowed_mimes = FAVICON_IMAGE_MIMES if asset_type == "favicon" else BASE_IMAGE_MIMES
        allowed_exts = ALLOWED_EXTS_FAVICON if asset_type == "favicon" else ALLOWED_EXTS_STANDARD

        if content_type not in allowed_mimes:
            return Response(
                {
                    "detail": (
                        "Unsupported image type. Allowed: PNG, JPG, WEBP"
                        + (", ICO." if asset_type == "favicon" else ".")
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )
        if orig_ext and orig_ext not in allowed_exts:
            return Response(
                {"detail": f"Unsupported file extension '{orig_ext}'."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        ext = orig_ext if orig_ext in allowed_exts else allowed_mimes[content_type]
        filename = f"{asset_type}_{uuid.uuid4().hex}{ext}"

        target_dir = Path(settings.MEDIA_ROOT) / "branding" / str(company.id)
        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = target_dir / filename
        with open(target_path, "wb+") as dest:
            for chunk in uploaded.chunks():
                dest.write(chunk)

        media_prefix = "/" + str(getattr(settings, "MEDIA_URL", "/media/")).strip("/")
        relative_url = f"{media_prefix}/branding/{company.id}/{filename}"

        field_name = ASSET_FIELD_MAP[asset_type]
        setattr(company, field_name, relative_url)
        company.save(update_fields=[field_name])

        return Response(
            {
                "asset_type": asset_type,
                "url": request.build_absolute_uri(relative_url),
                "relative_url": relative_url,
                "branding": serialize_company_branding(company, request=request),
            },
            status=status.HTTP_200_OK,
        )
