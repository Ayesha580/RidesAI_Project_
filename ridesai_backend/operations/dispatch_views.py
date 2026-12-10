"""
Zero-Wait Cross-Department Dispatch Service & REST API Views.
Strictly tenant-isolated and gated by `has_company_feature(company, "zero_wait_dispatch")`.
"""

import re
from typing import Any, Dict, List, Optional

from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.permissions import BasePermission, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from accounts.permissions import IsCompanyPaymentActive
from companies.features import has_company_feature
from companies.models import Company
from .models import Appointment, Customer, DispatchTicket, Order


VALID_DISPATCH_STATUSES = {
    DispatchTicket.STATUS_PENDING,
    DispatchTicket.STATUS_PREPARING,
    DispatchTicket.STATUS_READY_FOR_PICKUP,
    DispatchTicket.STATUS_COLLECTED,
    DispatchTicket.STATUS_CANCELLED,
}

NEXT_STATUS_MAP = {
    DispatchTicket.STATUS_PENDING: DispatchTicket.STATUS_PREPARING,
    DispatchTicket.STATUS_PREPARING: DispatchTicket.STATUS_READY_FOR_PICKUP,
    DispatchTicket.STATUS_READY_FOR_PICKUP: DispatchTicket.STATUS_COLLECTED,
}


def _is_superadmin(user) -> bool:
    return bool(
        user
        and user.is_authenticated
        and (user.is_superuser or getattr(user, "role", "") == User.ROLE_SUPERADMIN)
    )


class HasZeroWaitDispatchPermission(BasePermission):
    """
    - SuperAdmin / superuser: unconditionally allowed (can pass `company_id`).
    - Company Owner / Staff: must have active subscription AND `zero_wait_dispatch` enabled.
      Returns HTTP 403 with `code: "feature_not_enabled"` when disabled (e.g., PK default).
    """

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False

        if _is_superadmin(user):
            return True

        if not IsCompanyPaymentActive().has_permission(request, view):
            return False

        fresh_company = (
            Company.objects.filter(pk=user.company_id)
            .only("id", "country", "feature_overrides")
            .first()
            if getattr(user, "company_id", None)
            else None
        )
        if not has_company_feature(fresh_company, "zero_wait_dispatch"):
            raise PermissionDenied(
                {
                    "detail": "Zero-Wait Cross-Department Dispatch is not enabled for your region or plan.",
                    "code": "feature_not_enabled",
                    "feature": "zero_wait_dispatch",
                }
            )
        return True


def _resolve_dispatch_company(request) -> Company:
    if _is_superadmin(request.user):
        raw_id = request.query_params.get("company_id") or request.data.get("company_id")
        if raw_id not in (None, ""):
            try:
                cid = int(raw_id)
            except (TypeError, ValueError):
                raise ValidationError({"company_id": "company_id must be an integer."})
            return get_object_or_404(Company, pk=cid)
        if getattr(request.user, "company_id", None):
            return request.user.company
        raise ValidationError({"company_id": "SuperAdmin requests must specify company_id."})

    company = getattr(request.user, "company", None)
    if not company:
        raise ValidationError({"detail": "Authenticated user does not belong to a company."})
    return company


def _next_ticket_code_locked(company: Company) -> str:
    last_num = 1000
    existing_codes = DispatchTicket.objects.select_for_update().filter(company=company).values_list("ticket_code", flat=True)
    for code in existing_codes:
        m = re.search(r"(\d+)$", str(code or ""))
        if m:
            val = int(m.group(1))
            if val > last_num:
                last_num = val
    return f"DSP-{last_num + 1}"


def _format_items_summary(items_summary: str, items_json: Any) -> str:
    clean = str(items_summary or "").strip()
    if clean:
        return clean
    if isinstance(items_json, list) and items_json:
        parts: List[str] = []
        for entry in items_json:
            if isinstance(entry, dict):
                qty = entry.get("quantity") or entry.get("qty") or 1
                name = entry.get("name") or entry.get("title") or "Item"
                parts.append(f"{qty}x {name}")
            else:
                parts.append(str(entry))
        return ", ".join(p for p in parts if p)
    return ""


def serialize_dispatch_ticket(ticket: DispatchTicket) -> Dict[str, Any]:
    return {
        "id": ticket.id,
        "ticket_code": ticket.ticket_code,
        "source_department": ticket.source_department,
        "target_department": ticket.target_department,
        "order_id": ticket.order_id,
        "order_number": ticket.order.order_number if ticket.order_id and getattr(ticket, "order", None) else "",
        "appointment_id": ticket.appointment_id,
        "customer_id": ticket.customer_id,
        "reference_code": ticket.reference_code,
        "customer_name": ticket.customer_name,
        "customer_phone": ticket.customer_phone,
        "items_summary": ticket.items_summary,
        "items_json": ticket.items_json if isinstance(ticket.items_json, list) else [],
        "notes": ticket.notes,
        "priority": ticket.priority,
        "status": ticket.status,
        "assigned_to": ticket.assigned_to,
        "ready_at": ticket.ready_at.isoformat() if ticket.ready_at else None,
        "collected_at": ticket.collected_at.isoformat() if ticket.collected_at else None,
        "created_at": ticket.created_at.isoformat() if ticket.created_at else None,
        "updated_at": ticket.updated_at.isoformat() if ticket.updated_at else None,
    }


def create_dispatch_ticket_atomic(
    company: Company,
    *,
    target_department: str,
    source_department: str = "counter",
    customer_name: str = "",
    customer_phone: str = "",
    items_summary: str = "",
    items_json: Optional[List[Any]] = None,
    notes: str = "",
    priority: str = DispatchTicket.PRIORITY_NORMAL,
    order: Optional[Order] = None,
    appointment: Optional[Appointment] = None,
    customer: Optional[Customer] = None,
    reference_code: str = "",
    created_by=None,
    assigned_to: str = "",
) -> DispatchTicket:
    clean_target = str(target_department or "").strip().lower()
    if not clean_target:
        raise ValidationError({"target_department": "target_department is required."})

    clean_source = str(source_department or "counter").strip().lower() or "counter"
    clean_priority = str(priority or DispatchTicket.PRIORITY_NORMAL).strip().lower()
    if clean_priority not in (DispatchTicket.PRIORITY_NORMAL, DispatchTicket.PRIORITY_URGENT):
        clean_priority = DispatchTicket.PRIORITY_NORMAL

    safe_items = items_json if isinstance(items_json, list) else []
    summary_text = _format_items_summary(items_summary, safe_items)
    if not summary_text and order is not None:
        order_items = list(order.items.all())
        summary_text = ", ".join(f"{it.quantity}x {it.item_name}" for it in order_items)
        if not safe_items and order_items:
            safe_items = [
                {"name": it.item_name, "quantity": int(it.quantity) if it.quantity == int(it.quantity) else float(it.quantity)}
                for it in order_items
            ]

    final_name = str(customer_name or "").strip() or (order.customer_name if order else "") or (appointment.patient_name if appointment else "") or (customer.name if customer else "")
    final_phone = str(customer_phone or "").strip() or (order.customer_phone if order else "") or (appointment.patient_phone if appointment else "") or (customer.phone if customer else "")
    final_ref = str(reference_code or "").strip() or (order.order_number if order else "") or (appointment.appointment_number if appointment else "")

    with transaction.atomic():
        ticket_code = _next_ticket_code_locked(company)
        ticket = DispatchTicket.objects.create(
            company=company,
            ticket_code=ticket_code,
            source_department=clean_source[:64],
            target_department=clean_target[:64],
            order=order,
            appointment=appointment,
            customer=customer,
            reference_code=final_ref[:64],
            customer_name=final_name[:150],
            customer_phone=final_phone[:40],
            items_summary=summary_text,
            items_json=safe_items,
            notes=str(notes or "").strip(),
            priority=clean_priority,
            status=DispatchTicket.STATUS_PENDING,
            created_by=created_by,
            assigned_to=str(assigned_to or "").strip()[:120],
        )
    return ticket


def advance_dispatch_ticket_atomic(
    ticket: DispatchTicket,
    *,
    next_status: Optional[str] = None,
    assigned_to: Optional[str] = None,
    notes: Optional[str] = None,
    priority: Optional[str] = None,
    target_department: Optional[str] = None,
) -> DispatchTicket:
    with transaction.atomic():
        locked = DispatchTicket.objects.select_for_update().get(pk=ticket.pk)
        update_fields = ["updated_at"]

        if next_status is not None and str(next_status).strip():
            clean_st = str(next_status).strip().lower()
        else:
            if locked.status not in NEXT_STATUS_MAP:
                raise ValidationError({"status": f"Ticket is already '{locked.status}' and cannot auto-advance."})
            clean_st = NEXT_STATUS_MAP[locked.status]

        if clean_st not in VALID_DISPATCH_STATUSES:
            raise ValidationError({"status": f"Invalid status '{clean_st}'."})

        now = timezone.now()
        if clean_st != locked.status:
            locked.status = clean_st
            update_fields.append("status")
            if clean_st == DispatchTicket.STATUS_READY_FOR_PICKUP and not locked.ready_at:
                locked.ready_at = now
                update_fields.append("ready_at")
            elif clean_st == DispatchTicket.STATUS_COLLECTED:
                if not locked.ready_at:
                    locked.ready_at = now
                    update_fields.append("ready_at")
                if not locked.collected_at:
                    locked.collected_at = now
                    update_fields.append("collected_at")

        if assigned_to is not None:
            locked.assigned_to = str(assigned_to).strip()[:120]
            update_fields.append("assigned_to")
        if notes is not None:
            locked.notes = str(notes).strip()
            update_fields.append("notes")
        if priority is not None:
            clean_pri = str(priority).strip().lower()
            if clean_pri in (DispatchTicket.PRIORITY_NORMAL, DispatchTicket.PRIORITY_URGENT):
                locked.priority = clean_pri
                update_fields.append("priority")
        if target_department is not None and str(target_department).strip():
            locked.target_department = str(target_department).strip().lower()[:64]
            update_fields.append("target_department")

        locked.save(update_fields=list(dict.fromkeys(update_fields)))
        return locked


def _build_dispatch_counts(company: Company) -> Dict[str, Any]:
    qs = DispatchTicket.objects.filter(company=company)
    today = timezone.localdate()
    return {
        "pending": qs.filter(status=DispatchTicket.STATUS_PENDING).count(),
        "preparing": qs.filter(status=DispatchTicket.STATUS_PREPARING).count(),
        "ready_for_pickup": qs.filter(status=DispatchTicket.STATUS_READY_FOR_PICKUP).count(),
        "collected": qs.filter(status=DispatchTicket.STATUS_COLLECTED).count(),
        "collected_today": qs.filter(
            status=DispatchTicket.STATUS_COLLECTED,
            updated_at__date=today,
        ).count(),
        "cancelled": qs.filter(status=DispatchTicket.STATUS_CANCELLED).count(),
        "urgent": qs.filter(
            priority=DispatchTicket.PRIORITY_URGENT,
            status__in=[
                DispatchTicket.STATUS_PENDING,
                DispatchTicket.STATUS_PREPARING,
                DispatchTicket.STATUS_READY_FOR_PICKUP,
            ],
        ).count(),
        "total": qs.count(),
    }


class DispatchTicketListCreateAPIView(APIView):
    permission_classes = [IsAuthenticated, HasZeroWaitDispatchPermission]

    def get(self, request):
        company = _resolve_dispatch_company(request)
        qs = DispatchTicket.objects.filter(company=company).select_related("order", "appointment", "customer")

        dept = (request.query_params.get("target_department") or request.query_params.get("department") or "").strip().lower()
        if dept and dept != "all":
            qs = qs.filter(target_department__iexact=dept)

        status_filter = (request.query_params.get("status") or "").strip().lower()
        if status_filter and status_filter != "all":
            qs = qs.filter(status=status_filter)

        priority_filter = (request.query_params.get("priority") or "").strip().lower()
        if priority_filter in (DispatchTicket.PRIORITY_NORMAL, DispatchTicket.PRIORITY_URGENT):
            qs = qs.filter(priority=priority_filter)

        search = (request.query_params.get("search") or request.query_params.get("q") or "").strip()
        if search:
            qs = qs.filter(
                Q(ticket_code__icontains=search)
                | Q(customer_name__icontains=search)
                | Q(customer_phone__icontains=search)
                | Q(items_summary__icontains=search)
                | Q(reference_code__icontains=search)
                | Q(notes__icontains=search)
            )

        rows = [serialize_dispatch_ticket(t) for t in qs[:150]]
        return Response({
            "results": rows,
            "counts": _build_dispatch_counts(company),
        })

    def post(self, request):
        company = _resolve_dispatch_company(request)
        data = request.data or {}

        order_obj = None
        if data.get("order_id"):
            order_obj = get_object_or_404(Order, pk=data.get("order_id"), company=company)
        appt_obj = None
        if data.get("appointment_id"):
            appt_obj = get_object_or_404(Appointment, pk=data.get("appointment_id"), company=company)
        cust_obj = None
        if data.get("customer_id"):
            cust_obj = get_object_or_404(Customer, pk=data.get("customer_id"), company=company)

        ticket = create_dispatch_ticket_atomic(
            company=company,
            target_department=data.get("target_department", ""),
            source_department=data.get("source_department", "counter"),
            customer_name=data.get("customer_name", ""),
            customer_phone=data.get("customer_phone", ""),
            items_summary=data.get("items_summary", ""),
            items_json=data.get("items_json"),
            notes=data.get("notes", ""),
            priority=data.get("priority", DispatchTicket.PRIORITY_NORMAL),
            order=order_obj,
            appointment=appt_obj,
            customer=cust_obj,
            reference_code=data.get("reference_code", ""),
            created_by=request.user,
            assigned_to=data.get("assigned_to", ""),
        )
        return Response(serialize_dispatch_ticket(ticket), status=status.HTTP_201_CREATED)


class DispatchSummaryAPIView(APIView):
    permission_classes = [IsAuthenticated, HasZeroWaitDispatchPermission]

    def get(self, request):
        company = _resolve_dispatch_company(request)
        counts = _build_dispatch_counts(company)
        active_tickets = DispatchTicket.objects.filter(
            company=company,
            status__in=[
                DispatchTicket.STATUS_PENDING,
                DispatchTicket.STATUS_PREPARING,
                DispatchTicket.STATUS_READY_FOR_PICKUP,
            ],
        )
        by_dept: Dict[str, int] = {}
        for row in active_tickets.values_list("target_department", flat=True):
            key = (row or "other").lower()
            by_dept[key] = by_dept.get(key, 0) + 1
        return Response({
            "counts": counts,
            "by_department": by_dept,
        })


class DispatchTicketDetailAPIView(APIView):
    permission_classes = [IsAuthenticated, HasZeroWaitDispatchPermission]

    def get(self, request, pk):
        company = _resolve_dispatch_company(request)
        ticket = get_object_or_404(DispatchTicket, pk=pk, company=company)
        return Response(serialize_dispatch_ticket(ticket))

    def patch(self, request, pk):
        company = _resolve_dispatch_company(request)
        ticket = get_object_or_404(DispatchTicket, pk=pk, company=company)
        data = request.data or {}
        updated = advance_dispatch_ticket_atomic(
            ticket,
            next_status=data.get("status") if "status" in data else ticket.status,
            assigned_to=data.get("assigned_to") if "assigned_to" in data else None,
            notes=data.get("notes") if "notes" in data else None,
            priority=data.get("priority") if "priority" in data else None,
            target_department=data.get("target_department") if "target_department" in data else None,
        )
        return Response(serialize_dispatch_ticket(updated))

    def delete(self, request, pk):
        company = _resolve_dispatch_company(request)
        ticket = get_object_or_404(DispatchTicket, pk=pk, company=company)
        ticket.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class DispatchTicketAdvanceAPIView(APIView):
    permission_classes = [IsAuthenticated, HasZeroWaitDispatchPermission]

    def post(self, request, pk):
        company = _resolve_dispatch_company(request)
        ticket = get_object_or_404(DispatchTicket, pk=pk, company=company)
        data = request.data or {}
        updated = advance_dispatch_ticket_atomic(
            ticket,
            next_status=data.get("status"),
            assigned_to=data.get("assigned_to") if "assigned_to" in data else None,
            notes=data.get("notes") if "notes" in data else None,
        )
        return Response(serialize_dispatch_ticket(updated))
