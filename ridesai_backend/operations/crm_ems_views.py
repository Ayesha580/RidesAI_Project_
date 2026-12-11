"""
Modular CRM & EMS Add-On Views + Owner Module Toggles.
Strictly tenant-isolated (`company`) and gated by country/feature flags + owner module toggles.
"""

from datetime import datetime
import re
from typing import Any, Dict, List, Optional

from django.db.models import Count, Max, Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date, parse_datetime
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.permissions import IsCompanyPaymentActive
from companies.features import get_company_feature_flags, has_company_feature
from companies.models import Company
from .models import (
    Customer,
    CustomerCRMProfile,
    CustomerFollowUp,
    DispatchTicket,
    Order,
    RestaurantGuestProfile,
    StaffShift,
)


def _is_superadmin(user) -> bool:
    return bool(
        user
        and user.is_authenticated
        and (user.is_superuser or getattr(user, "role", "") == User.ROLE_SUPERADMIN)
    )


def _fresh_company_for_user(user) -> Optional[Company]:
    if not getattr(user, "company_id", None):
        return None
    return (
        Company.objects.filter(pk=user.company_id)
        .only("id", "name", "country", "feature_overrides", "crm_enabled", "ems_enabled", "business_type")
        .first()
    )


def _resolve_company_or_400(request) -> Company:
    if _is_superadmin(request.user):
        raw_id = request.query_params.get("company_id") or request.data.get("company_id")
        if raw_id not in (None, ""):
            try:
                cid = int(raw_id)
            except (TypeError, ValueError):
                raise ValidationError({"company_id": "company_id must be an integer."})
            return get_object_or_404(Company, pk=cid)
        if getattr(request.user, "company_id", None):
            return _fresh_company_for_user(request.user)
        raise ValidationError({"company_id": "SuperAdmin requests must specify company_id."})

    comp = _fresh_company_for_user(request.user)
    if not comp:
        raise ValidationError({"detail": "Authenticated user does not belong to a company."})
    return comp


class _BaseAddonPermission(BasePermission):
    feature_key: str = ""
    toggle_field: str = ""
    feature_label: str = "Modular Add-On"

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if _is_superadmin(user):
            return True
        if not IsCompanyPaymentActive().has_permission(request, view):
            return False

        fresh_company = _fresh_company_for_user(user)
        if not has_company_feature(fresh_company, self.feature_key):
            raise PermissionDenied(
                {
                    "detail": f"{self.feature_label} is not enabled for your region or plan.",
                    "code": "feature_not_enabled",
                    "feature": self.feature_key,
                }
            )
        if self.toggle_field and not bool(getattr(fresh_company, self.toggle_field, True)):
            raise PermissionDenied(
                {
                    "detail": f"{self.feature_label} is currently turned off in Settings -> Modular Add-Ons.",
                    "code": "module_disabled",
                    "feature": self.feature_key,
                }
            )
        return True


class HasCRMAddonPermission(_BaseAddonPermission):
    feature_key = "crm_addon"
    toggle_field = "crm_enabled"
    feature_label = "CRM Add-On"


class HasEMSAddonPermission(_BaseAddonPermission):
    feature_key = "ems_addon"
    toggle_field = "ems_enabled"
    feature_label = "EMS & Shifts Add-On"


class HasModularAddonsTogglePermission(BasePermission):
    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if _is_superadmin(user):
            return True
        if getattr(user, "role", "") != User.ROLE_OWNER:
            return False
        if not IsCompanyPaymentActive().has_permission(request, view):
            return False

        fresh_company = _fresh_company_for_user(user)
        enabled = (
            has_company_feature(fresh_company, "modular_addons")
            or has_company_feature(fresh_company, "crm_addon")
            or has_company_feature(fresh_company, "ems_addon")
        )
        if not enabled:
            raise PermissionDenied(
                {
                    "detail": "Modular CRM & EMS Add-Ons are not enabled for your region or plan.",
                    "code": "feature_not_enabled",
                    "feature": "modular_addons",
                }
            )
        return True


def _serialize_crm_profile(prof: CustomerCRMProfile, order_stats: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    stats = order_stats or {}
    total_spent_val = float(stats.get("total_spent", 0.0))
    last_order_dt = stats.get("last_order_at")
    return {
        "id": prof.id,
        "has_crm_profile": True,
        "customer_id": prof.customer_id,
        "customer_name": prof.customer_name or (prof.customer.name if prof.customer else "") or stats.get("customer_name", ""),
        "customer_phone": prof.customer_phone,
        "customer_email": prof.customer_email,
        "segment": prof.segment,
        "segment_display": prof.get_segment_display(),
        "tags": prof.tags if isinstance(prof.tags, list) else [],
        "internal_notes": prof.internal_notes,
        "last_contacted_at": prof.last_contacted_at.isoformat() if prof.last_contacted_at else None,
        "orders_count": int(stats.get("orders_count", 0)),
        "total_spent": total_spent_val,
        "total_spend": total_spent_val,
        "last_order_at": last_order_dt.isoformat() if last_order_dt else None,
        "pending_followups_count": prof.followups.filter(status=CustomerFollowUp.STATUS_PENDING).count(),
        "created_at": prof.created_at.isoformat() if prof.created_at else None,
        "updated_at": prof.updated_at.isoformat() if prof.updated_at else None,
    }


def _phone_match_key(phone: Optional[str]) -> str:
    raw = str(phone or "").strip()
    digits = re.sub(r"\D", "", raw)
    if len(digits) >= 10:
        return digits[-10:]
    return raw.lower()


_GENERIC_CUSTOMER_NAMES = {
    "",
    "customer",
    "guest",
    "valued customer",
    "walk-in customer",
    "walkin customer",
    "unknown",
    "user",
    "external pos customer",
}


def _is_generic_customer_name(name: Optional[str]) -> bool:
    return str(name or "").strip().lower() in _GENERIC_CUSTOMER_NAMES


def _pick_best_name(*candidates: Optional[str]) -> str:
    for cand in candidates:
        clean = str(cand or "").strip()
        if clean and not _is_generic_customer_name(clean):
            return clean
    for cand in candidates:
        clean = str(cand or "").strip()
        if clean:
            return clean
    return "Customer"


def _sync_restaurant_guest_vip(company: Company, phone: str, is_vip: bool, customer_name: str = "") -> None:
    pkey = _phone_match_key(phone)
    if not pkey:
        return
    guest = RestaurantGuestProfile.objects.filter(company=company, phone=phone).first()
    if not guest and len(pkey) >= 7:
        guest = RestaurantGuestProfile.objects.filter(company=company, phone__icontains=pkey).first()
    if guest:
        update_fields = ["is_vip_override", "updated_at"]
        guest.is_vip_override = bool(is_vip)
        if customer_name and not _is_generic_customer_name(customer_name) and _is_generic_customer_name(guest.name):
            guest.name = customer_name[:160]
            update_fields.append("name")
        guest.save(update_fields=update_fields)


def _build_merged_crm_directory(company: Company) -> List[Dict[str, Any]]:
    """
    Combines explicit CustomerCRMProfile rows with existing company Customer,
    RestaurantGuestProfile, and Order customer records so /owner/crm and
    /owner/m/customers stay consistent without manual re-entry.
    """
    orders = list(
        Order.objects.filter(company=company)
        .exclude(status="cancelled")
        .only("customer_phone", "customer_name", "total", "created_at")
        .order_by("-created_at", "-id")
    )
    stats_by_key: Dict[str, Dict[str, Any]] = {}
    for o in orders:
        raw_phone = str(o.customer_phone or "").strip()
        key = _phone_match_key(raw_phone)
        if not key:
            continue
        bucket = stats_by_key.get(key)
        cand_name = str(o.customer_name or "").strip()
        if not bucket:
            bucket = {
                "raw_phone": raw_phone,
                "customer_name": cand_name if not _is_generic_customer_name(cand_name) else "",
                "orders_count": 0,
                "total_spent": 0.0,
                "last_order_at": o.created_at,
            }
            stats_by_key[key] = bucket
        bucket["orders_count"] += 1
        bucket["total_spent"] += float(o.total or 0)
        if cand_name and _is_generic_customer_name(bucket["customer_name"]) and not _is_generic_customer_name(cand_name):
            bucket["customer_name"] = cand_name
        if o.created_at and (not bucket["last_order_at"] or o.created_at > bucket["last_order_at"]):
            bucket["last_order_at"] = o.created_at

    # RestaurantGuestProfile lookup keyed by normalized phone (for VIP/tags/name consistency)
    guest_by_key: Dict[str, RestaurantGuestProfile] = {}
    for rgp in RestaurantGuestProfile.objects.filter(company=company).order_by("-updated_at", "-id"):
        gk = _phone_match_key(rgp.phone)
        if gk and gk not in guest_by_key:
            guest_by_key[gk] = rgp

    # Pending followups keyed by normalized phone (when crm_profile wasn't linked yet)
    pending_fu_by_key: Dict[str, int] = {}
    for fu_phone in CustomerFollowUp.objects.filter(
        company=company, status=CustomerFollowUp.STATUS_PENDING
    ).values_list("customer_phone", flat=True):
        fk = _phone_match_key(fu_phone)
        if fk:
            pending_fu_by_key[fk] = pending_fu_by_key.get(fk, 0) + 1

    merged: List[Dict[str, Any]] = []
    seen_phone_keys = set()
    seen_customer_ids = set()

    # 1. Explicit CRM profiles first
    profiles = (
        CustomerCRMProfile.objects.filter(company=company)
        .select_related("customer")
        .prefetch_related("followups")
    )
    for prof in profiles:
        pkey = _phone_match_key(prof.customer_phone)
        if pkey:
            seen_phone_keys.add(pkey)
        if prof.customer_id:
            seen_customer_ids.add(prof.customer_id)
        st = stats_by_key.get(pkey, {})
        guest = guest_by_key.get(pkey)
        serialized = _serialize_crm_profile(prof, st)
        serialized["customer_name"] = _pick_best_name(
            prof.customer_name,
            guest.name if guest else "",
            st.get("customer_name", ""),
            prof.customer.name if prof.customer else "",
        )
        if not serialized["pending_followups_count"] and pkey in pending_fu_by_key:
            serialized["pending_followups_count"] = pending_fu_by_key[pkey]
        merged.append(serialized)

    # 2. Existing Customer records without a CustomerCRMProfile yet
    for cust in Customer.objects.filter(company=company).order_by("-updated_at", "-id")[:300]:
        if cust.id in seen_customer_ids:
            continue
        pkey = _phone_match_key(cust.phone)
        if pkey and pkey in seen_phone_keys:
            continue
        st = stats_by_key.get(pkey, {})
        guest = guest_by_key.get(pkey)
        best_name = _pick_best_name(
            guest.name if guest else "",
            st.get("customer_name", ""),
            cust.name,
        )
        orders_cnt = int(st.get("orders_count", 0))
        guest_vip = bool(guest and guest.is_vip_override)
        guest_tags = list(guest.tags) if (guest and isinstance(guest.tags, list)) else []
        guest_notes = (guest.dietary_notes or "").strip() if guest else ""

        # Skip empty generic placeholder rows unless they have orders or explicit VIP/tags
        if _is_generic_customer_name(best_name) and orders_cnt == 0 and not guest_vip and not guest_tags:
            continue

        if pkey:
            seen_phone_keys.add(pkey)
        seen_customer_ids.add(cust.id)
        total_spent_val = float(st.get("total_spent", 0.0))
        last_ord_dt = st.get("last_order_at")
        seg = CustomerCRMProfile.SEGMENT_VIP if guest_vip else CustomerCRMProfile.SEGMENT_REGULAR
        merged.append({
            "id": None,
            "has_crm_profile": False,
            "customer_id": cust.id,
            "customer_name": best_name,
            "customer_phone": cust.phone,
            "customer_email": "",
            "segment": seg,
            "segment_display": "VIP" if seg == CustomerCRMProfile.SEGMENT_VIP else "Regular",
            "tags": guest_tags,
            "internal_notes": guest_notes,
            "last_contacted_at": None,
            "orders_count": orders_cnt,
            "total_spent": total_spent_val,
            "total_spend": total_spent_val,
            "last_order_at": last_ord_dt.isoformat() if last_ord_dt else None,
            "pending_followups_count": pending_fu_by_key.get(pkey, 0),
            "created_at": cust.created_at.isoformat() if cust.created_at else None,
            "updated_at": cust.updated_at.isoformat() if cust.updated_at else None,
        })

    # 3. Any remaining RestaurantGuestProfile / Order customers not yet added
    for gk, guest in guest_by_key.items():
        if gk in seen_phone_keys:
            continue
        st = stats_by_key.get(gk, {})
        best_name = _pick_best_name(guest.name, st.get("customer_name", ""))
        orders_cnt = int(st.get("orders_count", 0))
        if _is_generic_customer_name(best_name) and orders_cnt == 0 and not guest.is_vip_override and not guest.tags:
            continue
        seen_phone_keys.add(gk)
        total_spent_val = float(st.get("total_spent", 0.0))
        last_ord_dt = st.get("last_order_at")
        seg = CustomerCRMProfile.SEGMENT_VIP if guest.is_vip_override else CustomerCRMProfile.SEGMENT_REGULAR
        merged.append({
            "id": None,
            "has_crm_profile": False,
            "customer_id": None,
            "customer_name": best_name,
            "customer_phone": guest.display_phone or guest.phone,
            "customer_email": "",
            "segment": seg,
            "segment_display": "VIP" if seg == CustomerCRMProfile.SEGMENT_VIP else "Regular",
            "tags": list(guest.tags) if isinstance(guest.tags, list) else [],
            "internal_notes": (guest.dietary_notes or "").strip(),
            "last_contacted_at": None,
            "orders_count": orders_cnt,
            "total_spent": total_spent_val,
            "total_spend": total_spent_val,
            "last_order_at": last_ord_dt.isoformat() if last_ord_dt else None,
            "pending_followups_count": pending_fu_by_key.get(gk, 0),
            "created_at": guest.created_at.isoformat() if guest.created_at else None,
            "updated_at": guest.updated_at.isoformat() if guest.updated_at else None,
        })

    for pkey, st in stats_by_key.items():
        if pkey in seen_phone_keys:
            continue
        best_name = _pick_best_name(st.get("customer_name", ""))
        if _is_generic_customer_name(best_name) and int(st.get("orders_count", 0)) == 0:
            continue
        seen_phone_keys.add(pkey)
        total_spent_val = float(st.get("total_spent", 0.0))
        last_ord_dt = st.get("last_order_at")
        merged.append({
            "id": None,
            "has_crm_profile": False,
            "customer_id": None,
            "customer_name": best_name,
            "customer_phone": st.get("raw_phone", ""),
            "customer_email": "",
            "segment": CustomerCRMProfile.SEGMENT_REGULAR,
            "segment_display": "Regular",
            "tags": [],
            "internal_notes": "",
            "last_contacted_at": None,
            "orders_count": int(st.get("orders_count", 0)),
            "total_spent": total_spent_val,
            "total_spend": total_spent_val,
            "last_order_at": last_ord_dt.isoformat() if last_ord_dt else None,
            "pending_followups_count": pending_fu_by_key.get(pkey, 0),
            "created_at": None,
            "updated_at": last_ord_dt.isoformat() if last_ord_dt else None,
        })

    segment_rank = {
        CustomerCRMProfile.SEGMENT_VIP: 0,
        CustomerCRMProfile.SEGMENT_WHOLESALE: 1,
        CustomerCRMProfile.SEGMENT_AT_RISK: 2,
        CustomerCRMProfile.SEGMENT_REGULAR: 3,
    }
    merged.sort(
        key=lambda r: (
            segment_rank.get(r.get("segment"), 4),
            0 if r.get("has_crm_profile") else 1,
            -(int(r.get("orders_count") or 0)),
            -(float(r.get("total_spent") or 0.0)),
            (r.get("customer_name") or "").lower(),
        )
    )
    return merged


def _serialize_followup(fu: CustomerFollowUp, now_dt: Optional[datetime] = None) -> Dict[str, Any]:
    now = now_dt or timezone.now()
    is_overdue = bool(fu.status == CustomerFollowUp.STATUS_PENDING and fu.due_at and fu.due_at < now)
    return {
        "id": fu.id,
        "crm_profile_id": fu.crm_profile_id,
        "customer_id": fu.customer_id,
        "customer_name": fu.customer_name,
        "customer_phone": fu.customer_phone,
        "title": fu.title,
        "notes": fu.notes,
        "due_at": fu.due_at.isoformat() if fu.due_at else None,
        "status": fu.status,
        "is_overdue": is_overdue,
        "assigned_to": fu.assigned_to,
        "completed_at": fu.completed_at.isoformat() if fu.completed_at else None,
        "created_at": fu.created_at.isoformat() if fu.created_at else None,
        "updated_at": fu.updated_at.isoformat() if fu.updated_at else None,
    }


def _serialize_shift(shift: StaffShift) -> Dict[str, Any]:
    return {
        "id": shift.id,
        "staff_user_id": shift.staff_user_id,
        "staff_name": shift.staff_name,
        "department": shift.department,
        "role_label": shift.role_label,
        "shift_date": shift.shift_date.isoformat() if shift.shift_date else None,
        "start_time": shift.start_time.strftime("%H:%M") if shift.start_time else None,
        "end_time": shift.end_time.strftime("%H:%M") if shift.end_time else None,
        "status": shift.status,
        "checked_in_at": shift.checked_in_at.isoformat() if shift.checked_in_at else None,
        "checked_out_at": shift.checked_out_at.isoformat() if shift.checked_out_at else None,
        "notes": shift.notes,
        "created_at": shift.created_at.isoformat() if shift.created_at else None,
        "updated_at": shift.updated_at.isoformat() if shift.updated_at else None,
    }


class OwnerModulesToggleAPIView(APIView):
    permission_classes = [IsAuthenticated, HasModularAddonsTogglePermission]

    def get(self, request):
        company = _resolve_company_or_400(request)
        return Response({
            "company_id": company.id,
            "crm_enabled": bool(company.crm_enabled),
            "ems_enabled": bool(company.ems_enabled),
            "feature_flags": get_company_feature_flags(company),
        })

    def patch(self, request):
        company = _resolve_company_or_400(request)
        data = request.data or {}
        update_fields = []
        if "crm_enabled" in data:
            company.crm_enabled = bool(data["crm_enabled"])
            update_fields.append("crm_enabled")
        if "ems_enabled" in data:
            company.ems_enabled = bool(data["ems_enabled"])
            update_fields.append("ems_enabled")
        if update_fields:
            company.save(update_fields=update_fields)
        return Response({
            "company_id": company.id,
            "crm_enabled": bool(company.crm_enabled),
            "ems_enabled": bool(company.ems_enabled),
            "feature_flags": get_company_feature_flags(company),
        })


class CRMSummaryAPIView(APIView):
    permission_classes = [IsAuthenticated, HasCRMAddonPermission]

    def get(self, request):
        company = _resolve_company_or_400(request)
        now = timezone.now()
        profiles = CustomerCRMProfile.objects.filter(company=company)
        followups = CustomerFollowUp.objects.filter(company=company)
        repeat_customers = (
            Order.objects.filter(company=company)
            .exclude(status="cancelled")
            .exclude(customer_phone="")
            .values("customer_phone")
            .annotate(cnt=Count("id"))
            .filter(cnt__gte=2)
            .count()
        )
        directory = _build_merged_crm_directory(company)
        return Response({
            "vip_count": sum(1 for r in directory if r.get("segment") == CustomerCRMProfile.SEGMENT_VIP),
            "wholesale_count": sum(1 for r in directory if r.get("segment") == CustomerCRMProfile.SEGMENT_WHOLESALE),
            "at_risk_count": sum(1 for r in directory if r.get("segment") == CustomerCRMProfile.SEGMENT_AT_RISK),
            "total_tagged": profiles.count(),
            "total_customers": len(directory),
            "pending_followups": followups.filter(status=CustomerFollowUp.STATUS_PENDING).count(),
            "overdue_followups": followups.filter(
                status=CustomerFollowUp.STATUS_PENDING, due_at__lt=now
            ).count(),
            "completed_followups": followups.filter(status=CustomerFollowUp.STATUS_COMPLETED).count(),
            "repeat_customers": repeat_customers,
        })


def _clean_tags(raw_tags: Any) -> List[str]:
    if isinstance(raw_tags, str):
        raw_tags = [t.strip() for t in raw_tags.split(",")]
    if not isinstance(raw_tags, list):
        return []
    cleaned = []
    seen = set()
    for item in raw_tags:
        val = str(item or "").strip()
        if val and val.lower() not in seen:
            seen.add(val.lower())
            cleaned.append(val[:40])
    return cleaned


class CRMProfileListCreateAPIView(APIView):
    permission_classes = [IsAuthenticated, HasCRMAddonPermission]

    def get(self, request):
        company = _resolve_company_or_400(request)
        rows = _build_merged_crm_directory(company)

        segment = (request.query_params.get("segment") or "").strip().lower()
        if segment and segment != "all":
            rows = [r for r in rows if (r.get("segment") or "regular").lower() == segment]

        search = (request.query_params.get("search") or request.query_params.get("q") or "").strip().lower()
        if search:
            rows = [
                r for r in rows
                if search in (r.get("customer_name") or "").lower()
                or search in (r.get("customer_phone") or "").lower()
                or search in (r.get("customer_email") or "").lower()
                or search in (r.get("internal_notes") or "").lower()
                or any(search in str(t).lower() for t in (r.get("tags") or []))
            ]

        tag_filter = (request.query_params.get("tag") or "").strip().lower()
        if tag_filter:
            rows = [
                r for r in rows
                if isinstance(r.get("tags"), list) and any(tag_filter in str(t).lower() for t in r["tags"])
            ]

        return Response({
            "results": rows[:200],
        })

    def post(self, request):
        company = _resolve_company_or_400(request)
        data = request.data or {}

        linked_customer = None
        if data.get("customer_id"):
            linked_customer = Customer.objects.filter(company=company, pk=data["customer_id"]).first()

        phone = str(data.get("customer_phone") or "").strip()[:40] or (linked_customer.phone if linked_customer else "")
        if not phone:
            raise ValidationError({"customer_phone": "customer_phone is required."})

        segment = str(data.get("segment") or CustomerCRMProfile.SEGMENT_REGULAR).strip().lower()
        valid_segs = {c[0] for c in CustomerCRMProfile.SEGMENT_CHOICES}
        if segment not in valid_segs:
            raise ValidationError({"segment": f"Invalid segment '{segment}'."})

        pkey = _phone_match_key(phone)
        if not linked_customer:
            linked_customer = Customer.objects.filter(company=company, phone=phone).first()
            if not linked_customer and len(pkey) >= 7:
                linked_customer = Customer.objects.filter(company=company, phone__icontains=pkey).first()

        name_val = str(data.get("customer_name") or "").strip() or (linked_customer.name if linked_customer else "")
        tags_val = _clean_tags(data.get("tags"))
        notes_val = str(data.get("internal_notes") or "").strip()
        email_val = str(data.get("customer_email") or "").strip()

        existing = CustomerCRMProfile.objects.filter(company=company, customer_phone=phone).first()
        if not existing and linked_customer:
            existing = CustomerCRMProfile.objects.filter(company=company, customer=linked_customer).first()
        if not existing and len(pkey) >= 7:
            existing = CustomerCRMProfile.objects.filter(company=company, customer_phone__icontains=pkey).first()

        if existing:
            if name_val:
                existing.customer_name = name_val[:160]
            if email_val:
                existing.customer_email = email_val
            if "segment" in data:
                existing.segment = segment
            if "tags" in data:
                existing.tags = tags_val
            if "internal_notes" in data:
                existing.internal_notes = notes_val
            if linked_customer and not existing.customer_id:
                existing.customer = linked_customer
            existing.save()
            if "segment" in data:
                _sync_restaurant_guest_vip(
                    company,
                    existing.customer_phone,
                    existing.segment == CustomerCRMProfile.SEGMENT_VIP,
                    existing.customer_name,
                )
            merged_match = next(
                (r for r in _build_merged_crm_directory(company) if r.get("id") == existing.id),
                None,
            )
            return Response(merged_match or _serialize_crm_profile(existing), status=status.HTTP_200_OK)

        prof = CustomerCRMProfile.objects.create(
            company=company,
            customer=linked_customer,
            customer_name=name_val[:160],
            customer_phone=phone,
            customer_email=email_val,
            segment=segment,
            tags=tags_val,
            internal_notes=notes_val,
        )
        _sync_restaurant_guest_vip(
            company,
            prof.customer_phone,
            prof.segment == CustomerCRMProfile.SEGMENT_VIP,
            prof.customer_name,
        )
        merged_match = next(
            (r for r in _build_merged_crm_directory(company) if r.get("id") == prof.id),
            None,
        )
        return Response(merged_match or _serialize_crm_profile(prof), status=status.HTTP_201_CREATED)


class CRMProfileDetailAPIView(APIView):
    permission_classes = [IsAuthenticated, HasCRMAddonPermission]

    def get(self, request, pk):
        company = _resolve_company_or_400(request)
        prof = get_object_or_404(CustomerCRMProfile, pk=pk, company=company)
        return Response(_serialize_crm_profile(prof))

    def patch(self, request, pk):
        company = _resolve_company_or_400(request)
        prof = get_object_or_404(CustomerCRMProfile, pk=pk, company=company)
        data = request.data or {}
        if "customer_name" in data:
            prof.customer_name = str(data["customer_name"] or "").strip()[:160]
        if "customer_email" in data:
            prof.customer_email = str(data["customer_email"] or "").strip()
        if "segment" in data:
            seg = str(data["segment"] or "").strip().lower()
            valid_segs = {c[0] for c in CustomerCRMProfile.SEGMENT_CHOICES}
            if seg not in valid_segs:
                raise ValidationError({"segment": f"Invalid segment '{seg}'."})
            prof.segment = seg
        if "tags" in data:
            prof.tags = _clean_tags(data["tags"])
        if "internal_notes" in data:
            prof.internal_notes = str(data["internal_notes"] or "").strip()
        if "last_contacted_at" in data:
            dt = parse_datetime(str(data["last_contacted_at"])) if data["last_contacted_at"] else timezone.now()
            prof.last_contacted_at = dt
        prof.save()
        if "segment" in data:
            _sync_restaurant_guest_vip(
                company,
                prof.customer_phone,
                prof.segment == CustomerCRMProfile.SEGMENT_VIP,
                prof.customer_name,
            )
        merged_match = next(
            (r for r in _build_merged_crm_directory(company) if r.get("id") == prof.id),
            None,
        )
        return Response(merged_match or _serialize_crm_profile(prof))

    def delete(self, request, pk):
        company = _resolve_company_or_400(request)
        prof = get_object_or_404(CustomerCRMProfile, pk=pk, company=company)
        prof.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


def _parse_due_at(raw_due: Any) -> datetime:
    if not raw_due:
        return timezone.now() + timezone.timedelta(days=1)
    raw_str = str(raw_due).strip()
    dt = parse_datetime(raw_str)
    if dt is not None:
        if timezone.is_naive(dt):
            dt = timezone.make_aware(dt, timezone.get_current_timezone())
        return dt
    d = parse_date(raw_str)
    if d is not None:
        return timezone.make_aware(datetime.combine(d, datetime.min.time().replace(hour=12)), timezone.get_current_timezone())
    raise ValidationError({"due_at": "due_at must be a valid ISO datetime or YYYY-MM-DD date."})


class CRMFollowUpListCreateAPIView(APIView):
    permission_classes = [IsAuthenticated, HasCRMAddonPermission]

    def get(self, request):
        company = _resolve_company_or_400(request)
        now = timezone.now()
        qs = CustomerFollowUp.objects.filter(company=company)

        st = (request.query_params.get("status") or "").strip().lower()
        if st and st != "all":
            qs = qs.filter(status=st)
        if str(request.query_params.get("overdue") or "").strip().lower() in ("1", "true", "yes"):
            qs = qs.filter(status=CustomerFollowUp.STATUS_PENDING, due_at__lt=now)

        search = (request.query_params.get("search") or request.query_params.get("q") or "").strip()
        if search:
            qs = qs.filter(
                Q(title__icontains=search)
                | Q(customer_name__icontains=search)
                | Q(customer_phone__icontains=search)
                | Q(notes__icontains=search)
            )

        return Response({
            "results": [_serialize_followup(f, now_dt=now) for f in qs[:200]],
        })

    def post(self, request):
        company = _resolve_company_or_400(request)
        data = request.data or {}
        title = str(data.get("title") or "").strip()
        if not title:
            raise ValidationError({"title": "title is required."})

        due_dt = _parse_due_at(data.get("due_at"))
        phone = str(data.get("customer_phone") or "").strip()[:40]
        prof = None
        if data.get("crm_profile_id"):
            prof = get_object_or_404(CustomerCRMProfile, pk=data["crm_profile_id"], company=company)
            if not phone:
                phone = prof.customer_phone
        elif phone:
            prof = CustomerCRMProfile.objects.filter(company=company, customer_phone=phone).first()

        cust = prof.customer if (prof and prof.customer_id) else (
            Customer.objects.filter(company=company, phone=phone).first() if phone else None
        )
        cname = str(data.get("customer_name") or "").strip() or (prof.customer_name if prof else "") or (cust.name if cust else "")

        fu = CustomerFollowUp.objects.create(
            company=company,
            customer=cust,
            crm_profile=prof,
            customer_name=cname[:160],
            customer_phone=phone,
            title=title[:200],
            notes=str(data.get("notes") or "").strip(),
            due_at=due_dt,
            status=CustomerFollowUp.STATUS_PENDING,
            assigned_to=str(data.get("assigned_to") or "").strip()[:120],
            created_by=request.user,
        )
        return Response(_serialize_followup(fu), status=status.HTTP_201_CREATED)


class CRMFollowUpDetailAPIView(APIView):
    permission_classes = [IsAuthenticated, HasCRMAddonPermission]

    def get(self, request, pk):
        company = _resolve_company_or_400(request)
        fu = get_object_or_404(CustomerFollowUp, pk=pk, company=company)
        return Response(_serialize_followup(fu))

    def patch(self, request, pk):
        company = _resolve_company_or_400(request)
        fu = get_object_or_404(CustomerFollowUp, pk=pk, company=company)
        data = request.data or {}
        if "title" in data and str(data["title"] or "").strip():
            fu.title = str(data["title"]).strip()[:200]
        if "notes" in data:
            fu.notes = str(data["notes"] or "").strip()
        if "assigned_to" in data:
            fu.assigned_to = str(data["assigned_to"] or "").strip()[:120]
        if "due_at" in data and data["due_at"]:
            fu.due_at = _parse_due_at(data["due_at"])
        if "status" in data:
            st = str(data["status"] or "").strip().lower()
            valid_st = {c[0] for c in CustomerFollowUp.STATUS_CHOICES}
            if st not in valid_st:
                raise ValidationError({"status": f"Invalid status '{st}'."})
            fu.status = st
            if st == CustomerFollowUp.STATUS_COMPLETED and not fu.completed_at:
                fu.completed_at = timezone.now()
        fu.save()
        return Response(_serialize_followup(fu))

    def delete(self, request, pk):
        company = _resolve_company_or_400(request)
        fu = get_object_or_404(CustomerFollowUp, pk=pk, company=company)
        fu.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class CRMFollowUpCompleteAPIView(APIView):
    permission_classes = [IsAuthenticated, HasCRMAddonPermission]

    def post(self, request, pk):
        company = _resolve_company_or_400(request)
        fu = get_object_or_404(CustomerFollowUp, pk=pk, company=company)
        now = timezone.now()
        fu.status = CustomerFollowUp.STATUS_COMPLETED
        fu.completed_at = now
        fu.save(update_fields=["status", "completed_at", "updated_at"])
        if fu.crm_profile_id:
            CustomerCRMProfile.objects.filter(pk=fu.crm_profile_id).update(last_contacted_at=now)
        return Response(_serialize_followup(fu, now_dt=now))


def _parse_time_str(raw: Any):
    val = str(raw or "").strip()
    if not val:
        raise ValidationError({"time": "Time value (HH:MM) is required."})
    for fmt in ("%H:%M:%S", "%H:%M"):
        try:
            return datetime.strptime(val, fmt).time()
        except ValueError:
            continue
    raise ValidationError({"time": f"Invalid time format '{val}'. Use HH:MM."})


class EMSShiftListCreateAPIView(APIView):
    permission_classes = [IsAuthenticated, HasEMSAddonPermission]

    def get(self, request):
        company = _resolve_company_or_400(request)
        qs = StaffShift.objects.filter(company=company)

        date_q = (request.query_params.get("date") or request.query_params.get("shift_date") or "").strip()
        if date_q:
            parsed_d = parse_date(date_q)
            if parsed_d:
                qs = qs.filter(shift_date=parsed_d)

        dept = (request.query_params.get("department") or "").strip().lower()
        if dept and dept != "all":
            qs = qs.filter(department__iexact=dept)

        st = (request.query_params.get("status") or "").strip().lower()
        if st and st != "all":
            qs = qs.filter(status=st)

        search = (request.query_params.get("search") or request.query_params.get("q") or "").strip()
        if search:
            qs = qs.filter(
                Q(staff_name__icontains=search)
                | Q(department__icontains=search)
                | Q(role_label__icontains=search)
            )

        return Response({
            "results": [_serialize_shift(s) for s in qs[:200]],
        })

    def post(self, request):
        company = _resolve_company_or_400(request)
        data = request.data or {}
        staff_name = str(data.get("staff_name") or "").strip()
        if not staff_name:
            raise ValidationError({"staff_name": "staff_name is required."})

        shift_date = parse_date(str(data.get("shift_date") or "").strip()) if data.get("shift_date") else timezone.localdate()
        if not shift_date:
            raise ValidationError({"shift_date": "Invalid shift_date (expected YYYY-MM-DD)."})

        start_t = _parse_time_str(data.get("start_time") or "09:00")
        end_t = _parse_time_str(data.get("end_time") or "17:00")
        dept = str(data.get("department") or "counter").strip().lower()[:64] or "counter"

        shift = StaffShift.objects.create(
            company=company,
            staff_name=staff_name[:150],
            department=dept,
            role_label=str(data.get("role_label") or "").strip()[:80],
            shift_date=shift_date,
            start_time=start_t,
            end_time=end_t,
            status=StaffShift.STATUS_SCHEDULED,
            notes=str(data.get("notes") or "").strip(),
        )
        return Response(_serialize_shift(shift), status=status.HTTP_201_CREATED)


class EMSShiftDetailAPIView(APIView):
    permission_classes = [IsAuthenticated, HasEMSAddonPermission]

    def get(self, request, pk):
        company = _resolve_company_or_400(request)
        shift = get_object_or_404(StaffShift, pk=pk, company=company)
        return Response(_serialize_shift(shift))

    def patch(self, request, pk):
        company = _resolve_company_or_400(request)
        shift = get_object_or_404(StaffShift, pk=pk, company=company)
        data = request.data or {}
        if "staff_name" in data and str(data["staff_name"] or "").strip():
            shift.staff_name = str(data["staff_name"]).strip()[:150]
        if "department" in data and str(data["department"] or "").strip():
            shift.department = str(data["department"]).strip().lower()[:64]
        if "role_label" in data:
            shift.role_label = str(data["role_label"] or "").strip()[:80]
        if "notes" in data:
            shift.notes = str(data["notes"] or "").strip()
        if "status" in data:
            st = str(data["status"] or "").strip().lower()
            valid_st = {c[0] for c in StaffShift.STATUS_CHOICES}
            if st not in valid_st:
                raise ValidationError({"status": f"Invalid status '{st}'."})
            shift.status = st
        shift.save()
        return Response(_serialize_shift(shift))

    def delete(self, request, pk):
        company = _resolve_company_or_400(request)
        shift = get_object_or_404(StaffShift, pk=pk, company=company)
        shift.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class EMSShiftCheckInAPIView(APIView):
    permission_classes = [IsAuthenticated, HasEMSAddonPermission]

    def post(self, request, pk):
        company = _resolve_company_or_400(request)
        shift = get_object_or_404(StaffShift, pk=pk, company=company)
        now = timezone.now()
        shift.status = StaffShift.STATUS_ACTIVE
        if not shift.checked_in_at:
            shift.checked_in_at = now
        shift.save(update_fields=["status", "checked_in_at", "updated_at"])
        return Response(_serialize_shift(shift))


class EMSShiftCheckOutAPIView(APIView):
    permission_classes = [IsAuthenticated, HasEMSAddonPermission]

    def post(self, request, pk):
        company = _resolve_company_or_400(request)
        shift = get_object_or_404(StaffShift, pk=pk, company=company)
        now = timezone.now()
        shift.status = StaffShift.STATUS_COMPLETED
        if not shift.checked_in_at:
            shift.checked_in_at = now
        shift.checked_out_at = now
        shift.save(update_fields=["status", "checked_in_at", "checked_out_at", "updated_at"])
        return Response(_serialize_shift(shift))


class EMSAnalyticsAPIView(APIView):
    permission_classes = [IsAuthenticated, HasEMSAddonPermission]

    def get(self, request):
        company = _resolve_company_or_400(request)
        today = timezone.localdate()

        tickets = list(
            DispatchTicket.objects.filter(company=company).only(
                "target_department", "status", "created_at", "ready_at", "collected_at", "updated_at"
            )
        )
        ready_mins: List[float] = []
        collect_mins: List[float] = []
        dept_buckets: Dict[str, Dict[str, Any]] = {}
        completed_dispatches_today = 0

        for t in tickets:
            dept = (t.target_department or "other").strip().lower()
            bucket = dept_buckets.setdefault(
                dept,
                {
                    "department": dept,
                    "total_tickets": 0,
                    "active_tickets": 0,
                    "collected_tickets": 0,
                    "_ready_list": [],
                    "_collect_list": [],
                },
            )
            bucket["total_tickets"] += 1
            if t.status in (
                DispatchTicket.STATUS_PENDING,
                DispatchTicket.STATUS_PREPARING,
                DispatchTicket.STATUS_READY_FOR_PICKUP,
            ):
                bucket["active_tickets"] += 1
            if t.status == DispatchTicket.STATUS_COLLECTED:
                bucket["collected_tickets"] += 1
                if t.updated_at and t.updated_at.date() == today:
                    completed_dispatches_today += 1

            if t.ready_at and t.created_at:
                mins = max(0.0, (t.ready_at - t.created_at).total_seconds() / 60.0)
                ready_mins.append(mins)
                bucket["_ready_list"].append(mins)

            if t.collected_at and t.created_at:
                mins = max(0.0, (t.collected_at - t.created_at).total_seconds() / 60.0)
                collect_mins.append(mins)
                bucket["_collect_list"].append(mins)

        department_breakdown = []
        for dept, b in sorted(dept_buckets.items()):
            r_list = b.pop("_ready_list")
            c_list = b.pop("_collect_list")
            b["avg_ready_minutes"] = round(sum(r_list) / len(r_list), 1) if r_list else 0.0
            b["avg_collection_minutes"] = round(sum(c_list) / len(c_list), 1) if c_list else 0.0
            department_breakdown.append(b)

        shifts_qs = StaffShift.objects.filter(company=company)
        total_shifts = shifts_qs.count()
        active_shifts = shifts_qs.filter(status=StaffShift.STATUS_ACTIVE).count()
        completed_shifts = shifts_qs.filter(status=StaffShift.STATUS_COMPLETED).count()
        completion_rate = round((completed_shifts / total_shifts) * 100.0, 1) if total_shifts > 0 else 0.0

        completed_orders_count = Order.objects.filter(
            company=company, status=Order.STATUS_DELIVERED
        ).count()

        return Response({
            "avg_ready_minutes": round(sum(ready_mins) / len(ready_mins), 1) if ready_mins else 0.0,
            "avg_collection_minutes": round(sum(collect_mins) / len(collect_mins), 1) if collect_mins else 0.0,
            "completed_orders_count": completed_orders_count,
            "completed_dispatches_today": completed_dispatches_today,
            "active_shifts_count": active_shifts,
            "completed_shifts_count": completed_shifts,
            "total_shifts_count": total_shifts,
            "shift_completion_rate_pct": completion_rate,
            "department_breakdown": department_breakdown,
        })
