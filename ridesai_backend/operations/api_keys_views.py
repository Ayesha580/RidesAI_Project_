"""
SuperAdmin-Managed Developer API Keys & External Two-Way Partner API (/api/v1/external/).
- Clients NEVER create/view/revoke API keys themselves; only Platform SuperAdmin manages keys.
- External partner requests authenticate via `X-API-Key: rk_live_...` (or `Authorization: Api-Key ...`),
  check SHA-256 `key_hash`, enforce `has_company_feature(company, "developer_api")`, enforce scopes
  ("read" / "write"), and isolate all reads & writes strictly to `key.company`.
"""

from decimal import Decimal
import hashlib
import secrets
from typing import Any, Dict, List, Optional

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.authentication import BaseAuthentication
from rest_framework.exceptions import AuthenticationFailed, PermissionDenied, ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from companies.features import has_company_feature
from companies.models import CatalogItem, Company, Inventory
from .dispatch_views import (
    advance_dispatch_ticket_atomic,
    create_dispatch_ticket_atomic,
    serialize_dispatch_ticket,
)
from .models import (
    Customer,
    CustomerCRMProfile,
    DeveloperAPIKey,
    DispatchTicket,
    Order,
    OrderEvent,
    OrderItem,
)

VALID_SCOPES = {"read", "write"}


def _hash_api_key(raw_key: str) -> str:
    return hashlib.sha256((raw_key or "").encode("utf-8")).hexdigest()


def _is_superadmin(user) -> bool:
    return bool(
        user
        and user.is_authenticated
        and (user.is_superuser or getattr(user, "role", "") == User.ROLE_SUPERADMIN)
    )


class IsSuperAdminOnly(BasePermission):
    def has_permission(self, request, view):
        return _is_superadmin(request.user)


def _serialize_api_key(obj: DeveloperAPIKey) -> Dict[str, Any]:
    return {
        "id": obj.id,
        "company_id": obj.company_id,
        "name": obj.name,
        "key_prefix": obj.key_prefix,
        "scopes": obj.scopes if isinstance(obj.scopes, list) else [],
        "is_active": bool(obj.is_active),
        "last_used_at": obj.last_used_at.isoformat() if obj.last_used_at else None,
        "revoked_at": obj.revoked_at.isoformat() if obj.revoked_at else None,
        "created_at": obj.created_at.isoformat() if obj.created_at else None,
    }


class SuperAdminAPIKeyListCreateAPIView(APIView):
    permission_classes = [IsAuthenticated, IsSuperAdminOnly]

    def get(self, request):
        raw_cid = request.query_params.get("company_id")
        qs = DeveloperAPIKey.objects.all()
        if raw_cid not in (None, ""):
            try:
                qs = qs.filter(company_id=int(raw_cid))
            except (TypeError, ValueError):
                raise ValidationError({"company_id": "company_id must be an integer."})
        return Response({
            "results": [_serialize_api_key(k) for k in qs[:100]],
        })

    def post(self, request):
        data = request.data or {}
        raw_cid = data.get("company_id") or request.query_params.get("company_id")
        if raw_cid in (None, ""):
            raise ValidationError({"company_id": "company_id is required."})
        try:
            company = get_object_or_404(Company, pk=int(raw_cid))
        except (TypeError, ValueError):
            raise ValidationError({"company_id": "company_id must be an integer."})

        name = str(data.get("name") or "").strip() or "Partner Integration Key"
        raw_scopes = data.get("scopes")
        if raw_scopes is None:
            scopes = ["read", "write"]
        elif isinstance(raw_scopes, list):
            scopes = [str(s).strip().lower() for s in raw_scopes if str(s).strip().lower() in VALID_SCOPES]
            if not scopes:
                raise ValidationError({"scopes": "At least one valid scope ('read' or 'write') is required."})
        else:
            raise ValidationError({"scopes": "scopes must be a list of ['read', 'write']."})

        raw_key = f"rk_live_{secrets.token_hex(24)}"
        key_prefix = raw_key[:14]
        key_hash = _hash_api_key(raw_key)

        obj = DeveloperAPIKey.objects.create(
            company=company,
            name=name[:120],
            key_prefix=key_prefix,
            key_hash=key_hash,
            scopes=list(dict.fromkeys(scopes)),
            is_active=True,
            created_by=request.user,
        )
        payload = _serialize_api_key(obj)
        payload["raw_key"] = raw_key  # Returned ONLY once at creation
        return Response(payload, status=status.HTTP_201_CREATED)


class SuperAdminAPIKeyRevokeAPIView(APIView):
    permission_classes = [IsAuthenticated, IsSuperAdminOnly]

    def post(self, request, pk):
        key_obj = get_object_or_404(DeveloperAPIKey, pk=pk)
        key_obj.is_active = False
        if not key_obj.revoked_at:
            key_obj.revoked_at = timezone.now()
        key_obj.save(update_fields=["is_active", "revoked_at"])
        return Response(_serialize_api_key(key_obj))


class ExternalAPIClientPrincipal:
    is_authenticated = True
    is_active = True
    is_anonymous = False

    def __init__(self, company: Company, api_key: DeveloperAPIKey):
        self.company = company
        self.api_key = api_key
        self.id = None
        self.pk = None


def _extract_raw_api_key(request) -> str:
    direct = (request.META.get("HTTP_X_API_KEY") or "").strip()
    if direct:
        return direct
    auth_hdr = (request.META.get("HTTP_AUTHORIZATION") or "").strip()
    if auth_hdr.lower().startswith("api-key "):
        return auth_hdr[8:].strip()
    return ""


class DeveloperAPIKeyAuthentication(BaseAuthentication):
    """
    Validates `X-API-Key: rk_live_...` (or `Authorization: Api-Key ...`) by SHA-256 hash,
    verifies `is_active`, enforces `has_company_feature(company, "developer_api")`,
    and attaches `request.api_company` + `request.api_key`.
    """

    def authenticate_header(self, request):
        return "Api-Key"

    def authenticate(self, request):
        raw_key = _extract_raw_api_key(request)
        if not raw_key:
            raise AuthenticationFailed("Missing API key. Pass X-API-Key header.")

        key_hash = _hash_api_key(raw_key)
        key_obj = DeveloperAPIKey.objects.select_related("company").filter(key_hash=key_hash).first()
        if not key_obj or not key_obj.is_active:
            raise AuthenticationFailed("Invalid or revoked Developer API key.")

        fresh_company = (
            Company.objects.filter(pk=key_obj.company_id)
            .only("id", "name", "business_type", "country", "feature_overrides")
            .first()
        )
        if not has_company_feature(fresh_company, "developer_api"):
            raise PermissionDenied(
                {
                    "detail": "External Developer API is not enabled for this company's region or plan.",
                    "code": "feature_not_enabled",
                    "feature": "developer_api",
                }
            )

        DeveloperAPIKey.objects.filter(pk=key_obj.pk).update(last_used_at=timezone.now())
        request.api_key = key_obj
        request.api_company = fresh_company
        return (ExternalAPIClientPrincipal(fresh_company, key_obj), key_obj)


class HasExternalAPIScope(BasePermission):
    def has_permission(self, request, view):
        key_obj = getattr(request, "api_key", None)
        if not key_obj:
            return False
        scopes = set(key_obj.scopes if isinstance(key_obj.scopes, list) else [])
        required = "read" if request.method in ("GET", "HEAD", "OPTIONS") else "write"
        if required not in scopes:
            raise PermissionDenied(
                {
                    "detail": f"API key lacks required '{required}' scope.",
                    "code": "insufficient_scope",
                    "required_scope": required,
                }
            )
        return True


def _serialize_external_order(order: Order) -> Dict[str, Any]:
    return {
        "id": order.id,
        "order_number": order.order_number,
        "order_type": order.order_type,
        "status": order.status,
        "customer_name": order.customer_name,
        "customer_phone": order.customer_phone,
        "delivery_address": order.delivery_address,
        "subtotal": float(order.subtotal or 0),
        "delivery_fee": float(order.delivery_fee or 0),
        "total": float(order.total or 0),
        "notes": order.notes,
        "source": order.source,
        "items": [
            {
                "id": it.id,
                "item_name": it.item_name,
                "quantity": float(it.quantity),
                "unit_price": float(it.unit_price),
                "line_total": float(it.line_total),
            }
            for it in order.items.all()
        ],
        "created_at": order.created_at.isoformat() if order.created_at else None,
        "updated_at": order.updated_at.isoformat() if order.updated_at else None,
    }


class ExternalMeAPIView(APIView):
    authentication_classes = [DeveloperAPIKeyAuthentication]
    permission_classes = [HasExternalAPIScope]

    def get(self, request):
        company = request.api_company
        key_obj = request.api_key
        return Response({
            "company_id": company.id,
            "company_name": company.name,
            "business_type": company.business_type,
            "country": company.country,
            "key_name": key_obj.name,
            "key_prefix": key_obj.key_prefix,
            "scopes": key_obj.scopes if isinstance(key_obj.scopes, list) else [],
        })


class ExternalCatalogAPIView(APIView):
    authentication_classes = [DeveloperAPIKeyAuthentication]
    permission_classes = [HasExternalAPIScope]

    def get(self, request):
        company = request.api_company
        items = []
        catalog_rows = CatalogItem.objects.filter(company=company, is_available=True).select_related("inventory")[:200]
        for cat in catalog_rows:
            inv = getattr(cat, "inventory", None)
            in_stock = True if not inv or inv.is_unlimited else (inv.quantity > 0)
            items.append({
                "id": cat.id,
                "source_type": "catalog",
                "name": cat.name,
                "price": float(cat.price or 0),
                "unit": cat.unit or "",
                "in_stock": in_stock,
            })
        return Response({"results": items})


class ExternalOrderListCreateAPIView(APIView):
    authentication_classes = [DeveloperAPIKeyAuthentication]
    permission_classes = [HasExternalAPIScope]

    def get(self, request):
        company = request.api_company
        qs = Order.objects.filter(company=company).prefetch_related("items")
        st = (request.query_params.get("status") or "").strip().lower()
        if st:
            qs = qs.filter(status=st)
        search = (request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(order_number__icontains=search)
                | Q(customer_name__icontains=search)
                | Q(customer_phone__icontains=search)
            )
        return Response({
            "results": [_serialize_external_order(o) for o in qs[:100]],
        })

    def post(self, request):
        company = request.api_company
        data = request.data or {}
        customer_name = str(data.get("customer_name") or "").strip() or "External POS Customer"
        customer_phone = str(data.get("customer_phone") or "").strip()[:40]
        order_type = str(data.get("order_type") or Order.ORDER_TYPE_DELIVERY).strip().lower()
        if order_type not in (Order.ORDER_TYPE_DELIVERY, Order.ORDER_TYPE_DINE_IN, Order.ORDER_TYPE_TAKEAWAY):
            order_type = Order.ORDER_TYPE_DELIVERY
        raw_items = data.get("items") or []
        if not isinstance(raw_items, list) or not raw_items:
            raise ValidationError({"items": "At least one item object is required."})

        with transaction.atomic():
            resolved: List[Dict[str, Any]] = []
            subtotal = Decimal("0.00")
            for entry in raw_items:
                if not isinstance(entry, dict):
                    continue
                qty = Decimal(str(entry.get("quantity", 1) or 1))
                if qty <= 0:
                    raise ValidationError({"items": "Item quantity must be greater than 0."})

                cat = None
                if entry.get("catalog_item_id"):
                    cat = CatalogItem.objects.filter(company=company, pk=entry["catalog_item_id"]).first()
                req_name = str(entry.get("item_name") or entry.get("name") or "").strip()
                if not cat and req_name:
                    cat = (
                        CatalogItem.objects.filter(company=company, name__iexact=req_name).first()
                        or CatalogItem.objects.filter(company=company, name__icontains=req_name).first()
                    )

                final_name = req_name or (cat.name if cat else "External Item")
                if entry.get("unit_price") is not None:
                    unit_price = Decimal(str(entry["unit_price"]))
                elif cat is not None:
                    unit_price = Decimal(str(cat.price))
                else:
                    raise ValidationError({"items": f"unit_price is required for custom item '{final_name}'."})

                line_total = unit_price * qty
                subtotal += line_total
                resolved.append({
                    "cat": cat,
                    "name": final_name,
                    "qty": qty,
                    "unit_price": unit_price,
                    "line_total": line_total,
                })

            delivery_fee = Decimal(str(data.get("delivery_fee") or "0.00"))
            total = subtotal + delivery_fee
            order = Order.objects.create(
                company=company,
                order_type=order_type,
                customer_name=customer_name[:150],
                customer_phone=customer_phone,
                delivery_address=str(data.get("delivery_address") or "").strip(),
                status=Order.STATUS_NEW,
                subtotal=subtotal,
                delivery_fee=delivery_fee,
                total=total,
                notes=str(data.get("notes") or "").strip(),
                source="external_api",
            )
            for r in resolved:
                OrderItem.objects.create(
                    order=order,
                    item=r["cat"],
                    item_name=r["name"][:180],
                    quantity=r["qty"],
                    unit_price=r["unit_price"],
                    line_total=r["line_total"],
                )
            OrderEvent.objects.create(
                company=company,
                order=order,
                event_type="external_api_created",
                to_status=order.status,
                note=f"Created via Developer API key {request.api_key.key_prefix}...",
            )
        order.refresh_from_db()
        return Response(_serialize_external_order(order), status=status.HTTP_201_CREATED)


class ExternalOrderDetailAPIView(APIView):
    authentication_classes = [DeveloperAPIKeyAuthentication]
    permission_classes = [HasExternalAPIScope]

    def get(self, request, pk):
        order = get_object_or_404(Order.objects.prefetch_related("items"), pk=pk, company=request.api_company)
        return Response(_serialize_external_order(order))

    def patch(self, request, pk):
        order = get_object_or_404(Order.objects.prefetch_related("items"), pk=pk, company=request.api_company)
        data = request.data or {}
        valid_statuses = {c[0] for c in Order.STATUS_CHOICES}
        update_fields = []
        old_status = order.status
        if "status" in data and str(data["status"] or "").strip():
            new_st = str(data["status"]).strip().lower()
            if new_st not in valid_statuses:
                raise ValidationError({"status": f"Invalid status '{new_st}'."})
            order.status = new_st
            update_fields.append("status")
        if "notes" in data:
            order.notes = str(data["notes"] or "").strip()
            update_fields.append("notes")
        if "delivery_address" in data:
            order.delivery_address = str(data["delivery_address"] or "").strip()
            update_fields.append("delivery_address")
        if update_fields:
            update_fields.append("updated_at")
            order.save(update_fields=update_fields)
            OrderEvent.objects.create(
                company=request.api_company,
                order=order,
                event_type="external_api_updated",
                from_status=old_status,
                to_status=order.status,
                note=f"Updated via Developer API key {request.api_key.key_prefix}...",
            )
        return Response(_serialize_external_order(order))


class ExternalDispatchListCreateAPIView(APIView):
    authentication_classes = [DeveloperAPIKeyAuthentication]
    permission_classes = [HasExternalAPIScope]

    def get(self, request):
        qs = DispatchTicket.objects.filter(company=request.api_company)
        st = (request.query_params.get("status") or "").strip().lower()
        if st:
            qs = qs.filter(status=st)
        dept = (request.query_params.get("target_department") or "").strip().lower()
        if dept:
            qs = qs.filter(target_department__iexact=dept)
        return Response({
            "results": [serialize_dispatch_ticket(t) for t in qs[:100]],
        })

    def post(self, request):
        company = request.api_company
        data = request.data or {}
        order_obj = None
        if data.get("order_id"):
            order_obj = get_object_or_404(Order, pk=data["order_id"], company=company)
        ticket = create_dispatch_ticket_atomic(
            company=company,
            target_department=data.get("target_department", ""),
            source_department=data.get("source_department") or "external_api",
            customer_name=data.get("customer_name", ""),
            customer_phone=data.get("customer_phone", ""),
            items_summary=data.get("items_summary", ""),
            items_json=data.get("items_json"),
            notes=data.get("notes", ""),
            priority=data.get("priority", DispatchTicket.PRIORITY_NORMAL),
            order=order_obj,
            reference_code=data.get("reference_code", ""),
            assigned_to=data.get("assigned_to", ""),
        )
        return Response(serialize_dispatch_ticket(ticket), status=status.HTTP_201_CREATED)


class ExternalDispatchDetailAPIView(APIView):
    authentication_classes = [DeveloperAPIKeyAuthentication]
    permission_classes = [HasExternalAPIScope]

    def get(self, request, pk):
        ticket = get_object_or_404(DispatchTicket, pk=pk, company=request.api_company)
        return Response(serialize_dispatch_ticket(ticket))

    def patch(self, request, pk):
        ticket = get_object_or_404(DispatchTicket, pk=pk, company=request.api_company)
        data = request.data or {}
        updated = advance_dispatch_ticket_atomic(
            ticket,
            next_status=data.get("status") if "status" in data else ticket.status,
            assigned_to=data.get("assigned_to") if "assigned_to" in data else None,
            notes=data.get("notes") if "notes" in data else None,
            priority=data.get("priority") if "priority" in data else None,
        )
        return Response(serialize_dispatch_ticket(updated))


class ExternalCustomersAPIView(APIView):
    authentication_classes = [DeveloperAPIKeyAuthentication]
    permission_classes = [HasExternalAPIScope]

    def get(self, request):
        company = request.api_company
        profiles = {
            p.customer_phone: p
            for p in CustomerCRMProfile.objects.filter(company=company)
        }
        seen_phones = set()
        results: List[Dict[str, Any]] = []

        for c in Customer.objects.filter(company=company).order_by("-updated_at")[:150]:
            prof = profiles.get(c.phone)
            seen_phones.add(c.phone)
            results.append({
                "customer_id": c.id,
                "name": (prof.customer_name if prof and prof.customer_name else c.name),
                "phone": c.phone,
                "delivery_address": c.delivery_address,
                "segment": prof.segment if prof else "regular",
                "tags": (prof.tags if (prof and isinstance(prof.tags, list)) else []),
                "internal_notes": prof.internal_notes if prof else "",
            })

        for phone, prof in profiles.items():
            if phone not in seen_phones:
                results.append({
                    "customer_id": prof.customer_id,
                    "name": prof.customer_name,
                    "phone": prof.customer_phone,
                    "delivery_address": "",
                    "segment": prof.segment,
                    "tags": prof.tags if isinstance(prof.tags, list) else [],
                    "internal_notes": prof.internal_notes,
                })

        return Response({"results": results})
