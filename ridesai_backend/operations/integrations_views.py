"""
Owner-Scoped & SuperAdmin-Assisted Integration API Views
(Google Sheets Live Sync & Multi-Department Webhooks).
"""

from urllib.parse import urlparse

from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.permissions import IsCompanyPaymentActive
from companies.features import has_company_feature
from companies.models import Company
from .integrations_service import (
    GOOGLE_APPS_SCRIPT_TEMPLATE,
    GOOGLE_SHEETS_SETUP_INSTRUCTIONS,
    deliver_to_google_sheet,
    deliver_to_webhook,
    retry_delivery_log,
)
from .models import DepartmentWebhook, GoogleSheetConnection, IntegrationDeliveryLog


def _is_superadmin(user) -> bool:
    return bool(
        user
        and user.is_authenticated
        and (user.is_superuser or getattr(user, "role", "") == User.ROLE_SUPERADMIN)
    )


class IsOwnerOrSuperAdminForIntegrations(BasePermission):
    """
    - SuperAdmin / superuser: unconditionally allowed (can pass `company_id` for assisted setup).
    - Regular users: must be active-subscription Owner AND have `integrations_sheets_webhooks` enabled.
    """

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

        fresh_company = (
            Company.objects.filter(pk=user.company_id)
            .only("id", "country", "feature_overrides")
            .first()
            if getattr(user, "company_id", None)
            else None
        )
        if not has_company_feature(fresh_company, "integrations_sheets_webhooks"):
            raise PermissionDenied({
                "detail": "Google Sheets & External POS Webhooks are not enabled for your region or plan.",
                "code": "feature_not_enabled",
                "feature": "integrations_sheets_webhooks",
            })

        return True


def _resolve_target_company(request, require_for_superadmin: bool = True) -> Company:
    if _is_superadmin(request.user):
        raw_id = request.query_params.get("company_id") or request.data.get("company_id")
        if raw_id not in (None, ""):
            try:
                cid = int(raw_id)
            except (TypeError, ValueError):
                raise ValidationError({"company_id": "Invalid company_id."})
            return get_object_or_404(Company, pk=cid)
        if request.user.company:
            return request.user.company
        if require_for_superadmin:
            raise ValidationError({"company_id": "company_id is required for SuperAdmin assisted setup."})
        return None
    return request.user.company


def _resolve_scoped_object(model_cls, request, pk):
    if _is_superadmin(request.user):
        raw_id = request.query_params.get("company_id") or request.data.get("company_id")
        if raw_id not in (None, ""):
            return get_object_or_404(model_cls, pk=pk, company_id=raw_id)
        return get_object_or_404(model_cls, pk=pk)
    return get_object_or_404(model_cls, pk=pk, company=request.user.company)


def _validate_http_url(raw_url: str) -> str:
    url = (raw_url or "").strip()
    if not url:
        return ""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    return url


def _serialize_sheet(conn: GoogleSheetConnection) -> dict:
    return {
        "id": conn.id,
        "company_id": conn.company_id,
        "name": conn.name,
        "webhook_url": conn.webhook_url,
        "orders_sheet_name": conn.orders_sheet_name,
        "customers_sheet_name": conn.customers_sheet_name,
        "sync_orders": bool(conn.sync_orders),
        "sync_customers": bool(conn.sync_customers),
        "is_active": bool(conn.is_active),
        "last_synced_at": conn.last_synced_at.isoformat() if conn.last_synced_at else None,
        "last_error": conn.last_error or "",
        "created_at": conn.created_at.isoformat() if conn.created_at else None,
        "updated_at": conn.updated_at.isoformat() if conn.updated_at else None,
    }


def _serialize_webhook(hook: DepartmentWebhook) -> dict:
    return {
        "id": hook.id,
        "company_id": hook.company_id,
        "name": hook.name,
        "department": hook.department,
        "target_url": hook.target_url,
        "signing_secret": hook.signing_secret,
        "event_types": list(hook.event_types or []),
        "is_active": bool(hook.is_active),
        "last_triggered_at": hook.last_triggered_at.isoformat() if hook.last_triggered_at else None,
        "created_at": hook.created_at.isoformat() if hook.created_at else None,
        "updated_at": hook.updated_at.isoformat() if hook.updated_at else None,
    }


def _serialize_log(log: IntegrationDeliveryLog) -> dict:
    return {
        "id": log.id,
        "company_id": log.company_id,
        "integration_type": log.integration_type,
        "target_id": log.target_id,
        "target_name": log.target_name,
        "department": log.department,
        "event_type": log.event_type,
        "target_url": log.target_url,
        "payload_json": log.payload_json or {},
        "status": log.status,
        "http_status": log.http_status,
        "duration_ms": int(log.duration_ms or 0),
        "response_snippet": log.response_snippet or "",
        "error_message": log.error_message or "",
        "created_at": log.created_at.isoformat() if log.created_at else None,
    }


def _sample_test_payload(company: Company, vertical_override: str = "") -> dict:
    btype = (vertical_override or getattr(company, "business_type", "") or "all").strip().lower() or "all"
    now_iso = timezone.now().isoformat()
    return {
        "record_key": f"test:{company.id}:{int(timezone.now().timestamp())}",
        "vertical": btype,
        "department": btype,
        "order_code": f"TEST-{company.id}-1001",
        "customer_name": "Ayesha Khan (Test)",
        "customer_phone": "+923001234567",
        "status": "confirmed",
        "items_summary": "1x Sample Sync Check Item",
        "total_amount": 1250.0,
        "notes": "Test event from Rides AI Sheets & Webhooks console.",
        "updated_at": now_iso,
    }


INTEGRATION_PERMS = [IsAuthenticated, IsOwnerOrSuperAdminForIntegrations]


class GoogleSheetScriptGuideAPIView(APIView):
    permission_classes = INTEGRATION_PERMS

    def get(self, request):
        return Response({
            "script": GOOGLE_APPS_SCRIPT_TEMPLATE.strip(),
            "instructions": GOOGLE_SHEETS_SETUP_INSTRUCTIONS,
        })


class GoogleSheetConnectionListCreateAPIView(APIView):
    permission_classes = INTEGRATION_PERMS

    def get(self, request):
        company = _resolve_target_company(request)
        rows = GoogleSheetConnection.objects.filter(company=company).order_by("-created_at", "-id")
        return Response({"results": [_serialize_sheet(c) for c in rows]})

    def post(self, request):
        company = _resolve_target_company(request)
        name = str(request.data.get("name") or "").strip()[:160]
        webhook_url = _validate_http_url(str(request.data.get("webhook_url") or ""))
        if not name:
            return Response({"detail": "Please provide a connection name."}, status=status.HTTP_400_BAD_REQUEST)
        if not webhook_url:
            return Response(
                {"detail": "Please provide a valid http:// or https:// Google Apps Script Web App URL."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        orders_tab = str(request.data.get("orders_sheet_name") or "LiveOrders").strip()[:120] or "LiveOrders"
        cust_tab = str(request.data.get("customers_sheet_name") or "CustomerRecords").strip()[:120] or "CustomerRecords"
        sync_orders = request.data.get("sync_orders", True)
        sync_customers = request.data.get("sync_customers", True)
        is_active = request.data.get("is_active", True)

        conn = GoogleSheetConnection.objects.create(
            company=company,
            name=name,
            webhook_url=webhook_url,
            orders_sheet_name=orders_tab,
            customers_sheet_name=cust_tab,
            sync_orders=bool(sync_orders),
            sync_customers=bool(sync_customers),
            is_active=bool(is_active),
        )
        return Response(_serialize_sheet(conn), status=status.HTTP_201_CREATED)


class GoogleSheetConnectionDetailAPIView(APIView):
    permission_classes = INTEGRATION_PERMS

    def patch(self, request, pk):
        conn = _resolve_scoped_object(GoogleSheetConnection, request, pk)
        updated_fields = []

        if "name" in request.data:
            name = str(request.data.get("name") or "").strip()[:160]
            if not name:
                return Response({"detail": "Connection name cannot be empty."}, status=status.HTTP_400_BAD_REQUEST)
            conn.name = name
            updated_fields.append("name")

        if "webhook_url" in request.data:
            url = _validate_http_url(str(request.data.get("webhook_url") or ""))
            if not url:
                return Response(
                    {"detail": "Please provide a valid http:// or https:// URL."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            conn.webhook_url = url
            updated_fields.append("webhook_url")

        if "orders_sheet_name" in request.data:
            conn.orders_sheet_name = str(request.data.get("orders_sheet_name") or "LiveOrders").strip()[:120] or "LiveOrders"
            updated_fields.append("orders_sheet_name")

        if "customers_sheet_name" in request.data:
            conn.customers_sheet_name = str(request.data.get("customers_sheet_name") or "CustomerRecords").strip()[:120] or "CustomerRecords"
            updated_fields.append("customers_sheet_name")

        for bool_field in ("sync_orders", "sync_customers", "is_active"):
            if bool_field in request.data:
                setattr(conn, bool_field, bool(request.data.get(bool_field)))
                updated_fields.append(bool_field)

        if updated_fields:
            updated_fields.append("updated_at")
            conn.save(update_fields=updated_fields)

        return Response(_serialize_sheet(conn))

    def delete(self, request, pk):
        conn = _resolve_scoped_object(GoogleSheetConnection, request, pk)
        conn.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class GoogleSheetConnectionTestAPIView(APIView):
    permission_classes = INTEGRATION_PERMS

    def post(self, request, pk):
        conn = _resolve_scoped_object(GoogleSheetConnection, request, pk)
        payload = _sample_test_payload(conn.company)
        log = deliver_to_google_sheet(
            conn=conn,
            event_type="integration.test",
            department=payload["department"],
            payload=payload,
            record_type_override="order",
        )
        conn.refresh_from_db()
        return Response({"log": _serialize_log(log), "connection": _serialize_sheet(conn)})


class DepartmentWebhookListCreateAPIView(APIView):
    permission_classes = INTEGRATION_PERMS

    def get(self, request):
        company = _resolve_target_company(request)
        rows = DepartmentWebhook.objects.filter(company=company).order_by("-created_at", "-id")
        return Response({"results": [_serialize_webhook(w) for w in rows]})

    def post(self, request):
        company = _resolve_target_company(request)
        name = str(request.data.get("name") or "").strip()[:160]
        target_url = _validate_http_url(str(request.data.get("target_url") or ""))
        if not name:
            return Response({"detail": "Please provide a webhook name."}, status=status.HTTP_400_BAD_REQUEST)
        if not target_url:
            return Response(
                {"detail": "Please provide a valid http:// or https:// target URL."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        department = str(request.data.get("department") or "all").strip()[:64] or "all"
        raw_events = request.data.get("event_types")
        if isinstance(raw_events, list) and raw_events:
            event_types = [str(e).strip() for e in raw_events if str(e).strip()]
        else:
            event_types = list(DepartmentWebhook.DEFAULT_EVENTS)
        signing_secret = str(request.data.get("signing_secret") or "").strip()[:128]
        is_active = request.data.get("is_active", True)

        hook = DepartmentWebhook.objects.create(
            company=company,
            name=name,
            department=department,
            target_url=target_url,
            signing_secret=signing_secret,
            event_types=event_types,
            is_active=bool(is_active),
        )
        return Response(_serialize_webhook(hook), status=status.HTTP_201_CREATED)


class DepartmentWebhookDetailAPIView(APIView):
    permission_classes = INTEGRATION_PERMS

    def patch(self, request, pk):
        hook = _resolve_scoped_object(DepartmentWebhook, request, pk)
        updated_fields = []

        if "name" in request.data:
            name = str(request.data.get("name") or "").strip()[:160]
            if not name:
                return Response({"detail": "Webhook name cannot be empty."}, status=status.HTTP_400_BAD_REQUEST)
            hook.name = name
            updated_fields.append("name")

        if "target_url" in request.data:
            url = _validate_http_url(str(request.data.get("target_url") or ""))
            if not url:
                return Response(
                    {"detail": "Please provide a valid http:// or https:// URL."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
            hook.target_url = url
            updated_fields.append("target_url")

        if "department" in request.data:
            hook.department = str(request.data.get("department") or "all").strip()[:64] or "all"
            updated_fields.append("department")

        if "event_types" in request.data and isinstance(request.data.get("event_types"), list):
            evts = [str(e).strip() for e in request.data["event_types"] if str(e).strip()]
            if evts:
                hook.event_types = evts
                updated_fields.append("event_types")

        if "is_active" in request.data:
            hook.is_active = bool(request.data.get("is_active"))
            updated_fields.append("is_active")

        if updated_fields:
            updated_fields.append("updated_at")
            hook.save(update_fields=updated_fields)

        return Response(_serialize_webhook(hook))

    def delete(self, request, pk):
        hook = _resolve_scoped_object(DepartmentWebhook, request, pk)
        hook.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class DepartmentWebhookTestAPIView(APIView):
    permission_classes = INTEGRATION_PERMS

    def post(self, request, pk):
        hook = _resolve_scoped_object(DepartmentWebhook, request, pk)
        dept = hook.department if hook.department and hook.department != "all" else ""
        payload = _sample_test_payload(hook.company, vertical_override=dept)
        log = deliver_to_webhook(
            hook=hook,
            event_type="integration.test",
            department=hook.department or payload["department"],
            payload=payload,
        )
        hook.refresh_from_db()
        return Response({"log": _serialize_log(log), "webhook": _serialize_webhook(hook)})


class IntegrationDeliveryLogListAPIView(APIView):
    permission_classes = INTEGRATION_PERMS

    def get(self, request):
        company = _resolve_target_company(request)
        qs = IntegrationDeliveryLog.objects.filter(company=company).order_by("-created_at", "-id")
        itype = str(request.query_params.get("integration_type") or "").strip()
        if itype in (IntegrationDeliveryLog.TYPE_GOOGLE_SHEET, IntegrationDeliveryLog.TYPE_WEBHOOK):
            qs = qs.filter(integration_type=itype)
        st = str(request.query_params.get("status") or "").strip()
        if st in (IntegrationDeliveryLog.STATUS_SUCCESS, IntegrationDeliveryLog.STATUS_FAILED):
            qs = qs.filter(status=st)

        rows = list(qs[:100])
        return Response({"count": len(rows), "results": [_serialize_log(r) for r in rows]})


class IntegrationDeliveryLogRetryAPIView(APIView):
    permission_classes = INTEGRATION_PERMS

    def post(self, request, pk):
        log = _resolve_scoped_object(IntegrationDeliveryLog, request, pk)
        new_log = retry_delivery_log(log)
        return Response({"log": _serialize_log(new_log)})


class IntegrationLocalTestReceiverAPIView(APIView):
    """
    Lightweight local receiver endpoint for 1-click webhook testing without external tools.
    """

    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        sig = request.headers.get("X-Rides-Signature") or ""
        evt = request.headers.get("X-Rides-Event") or ""
        ts = request.headers.get("X-Rides-Timestamp") or ""
        keys = sorted(request.data.keys()) if isinstance(request.data, dict) else []
        return Response(
            {
                "received": True,
                "signature_present": bool(sig),
                "event": evt,
                "timestamp": ts,
                "keys": keys,
            },
            status=status.HTTP_200_OK,
        )
