"""
Retail / Store Platform API Views: Fulfillment (Packing & Dispatch), Returns & Exchanges, and Inventory Alerts.

Strictly multi-tenant isolated to request.user.company.
Protected by IsAuthenticated.
"""

import logging
from decimal import Decimal
from typing import Optional

from django.db.models import Q
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from companies.models import CatalogItem, Inventory
from operations.models import Order, OrderItem, ReturnRequest
from operations.order_state import is_valid_order_transition, get_allowed_next_statuses
from operations.notifications import send_status_notification

logger = logging.getLogger("operations.retail")


def _get_request_company(request):
    if getattr(request, "user", None) and request.user.is_authenticated:
        return getattr(request.user, "company", None)
    return None


ALLOWED_RETURN_TRANSITIONS = {
    ReturnRequest.STATUS_PENDING: {
        ReturnRequest.STATUS_APPROVED,
        ReturnRequest.STATUS_REJECTED,
    },
    ReturnRequest.STATUS_APPROVED: {
        ReturnRequest.STATUS_COMPLETED,
    },
    ReturnRequest.STATUS_REJECTED: set(),
    ReturnRequest.STATUS_COMPLETED: set(),
}


STAGE_STATUS_MAP = {
    "to_pack": [Order.STATUS_NEW, Order.STATUS_PENDING, Order.STATUS_CONFIRMED],
    "packing": [Order.STATUS_PREPARING],
    "ready": [Order.STATUS_PREPARED, Order.STATUS_READY],
    "dispatched": [
        Order.STATUS_ASSIGNED,
        Order.STATUS_PICKED_UP,
        Order.STATUS_ON_THE_WAY,
        Order.STATUS_OUT_FOR_DELIVERY,
    ],
    "delivered": [Order.STATUS_DELIVERED],
    "cancelled": [Order.STATUS_CANCELLED],
}


def _get_order_stage(order_status: str) -> str:
    st = (order_status or "").strip().lower()
    for stage, statuses in STAGE_STATUS_MAP.items():
        if st in statuses:
            return stage
    return "other"


def _serialize_fulfillment_order(order: Order) -> dict:
    items = [
        {
            "id": oi.id,
            "item_id": oi.item_id,
            "item_name": oi.item_name,
            "quantity": float(oi.quantity),
            "unit_price": str(oi.unit_price),
            "line_total": str(oi.line_total),
        }
        for oi in order.items.all()
    ]
    return {
        "id": order.id,
        "order_number": order.order_number,
        "customer_name": order.customer_name,
        "customer_phone": order.customer_phone,
        "customer_email": order.customer_email,
        "delivery_address": order.delivery_address,
        "status": order.status,
        "stage": _get_order_stage(order.status),
        "allowed_next_statuses": list(get_allowed_next_statuses(order.status)),
        "subtotal": str(order.subtotal),
        "delivery_fee": str(order.delivery_fee),
        "total": str(order.total),
        "notes": order.notes,
        "source": order.source,
        "assigned_to": order.assigned_to.email if order.assigned_to else None,
        "assigned_rider": order.assigned_rider.email if order.assigned_rider else None,
        "is_exchange": bool("EXCHANGE SWAP" in (order.notes or "") or order.exchange_requests.exists()),
        "items": items,
        "items_count": len(items),
        "created_at": order.created_at.isoformat(),
        "updated_at": order.updated_at.isoformat(),
    }


def _serialize_return_request(ret: ReturnRequest) -> dict:
    return {
        "id": ret.id,
        "return_number": ret.return_number,
        "order_id": ret.order_id,
        "order_number": ret.order_number or (ret.order.order_number if ret.order else ""),
        "customer_name": ret.customer_name,
        "customer_phone": ret.customer_phone,
        "item_summary": ret.item_summary,
        "reason": ret.reason,
        "request_type": ret.request_type,
        "status": ret.status,
        "staff_notes": ret.staff_notes,
        "replacement_order_id": ret.replacement_order_id,
        "replacement_order_number": ret.replacement_order.order_number if ret.replacement_order else None,
        "allowed_next_statuses": list(ALLOWED_RETURN_TRANSITIONS.get(ret.status, set())),
        "created_at": ret.created_at.isoformat(),
        "updated_at": ret.updated_at.isoformat(),
    }


def complete_linked_exchanges_on_delivery(order: Order, company=None) -> list:
    """
    When an order transitions to 'delivered', check if it is linked as a replacement_order
    to any ReturnRequest(s) with request_type='exchange' and status='approved'.
    Automatically update their status to 'completed' and send WhatsApp completion notification.
    """
    if not order or (order.status or "").strip().lower() != Order.STATUS_DELIVERED:
        return []

    comp = company or getattr(order, "company", None)
    linked_requests = ReturnRequest.objects.filter(
        replacement_order=order,
        status=ReturnRequest.STATUS_APPROVED,
    )
    if comp:
        linked_requests = linked_requests.filter(company=comp)

    completed = []
    for ret in linked_requests:
        old_status = ret.status
        ret.status = ReturnRequest.STATUS_COMPLETED
        auto_note = f"Auto-completed upon delivery of replacement order #{order.order_number}."
        if ret.staff_notes:
            ret.staff_notes = f"{ret.staff_notes} | {auto_note}"
        else:
            ret.staff_notes = auto_note
        ret.save(update_fields=["status", "staff_notes", "updated_at"])
        completed.append(ret)

        if ret.customer_phone:
            try:
                send_status_notification(
                    company=comp or ret.company,
                    customer_phone=ret.customer_phone,
                    entity_type="exchange",
                    reference_id=ret.return_number,
                    new_status=ReturnRequest.STATUS_COMPLETED,
                    reason="Doorstep swap delivery completed",
                    previous_status=old_status,
                )
            except Exception as e:
                logger.warning(
                    "Failed to dispatch WhatsApp completion notification for exchange %s: %s",
                    ret.return_number, e
                )

    return completed


class RetailFulfillmentAPIView(APIView):
    """
    GET /api/retail/fulfillment/
    Lists orders for the retail packing & dispatch fulfillment board.
    Supports filtering by stage, status, or search query.
    Returns KPI counts across fulfillment stages.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=status.HTTP_403_FORBIDDEN)

        qs = Order.objects.filter(company=company).prefetch_related("items").select_related("assigned_to", "assigned_rider")

        # KPI counts across all company orders
        all_orders = list(qs)
        kpi_counts = {
            "total": len(all_orders),
            "to_pack": 0,
            "packing": 0,
            "ready": 0,
            "dispatched": 0,
            "delivered": 0,
            "cancelled": 0,
        }
        for o in all_orders:
            stage = _get_order_stage(o.status)
            if stage in kpi_counts:
                kpi_counts[stage] += 1

        # Apply filters
        stage_filter = request.query_params.get("stage", "").strip().lower()
        status_filter = request.query_params.get("status", "").strip().lower()
        search_query = request.query_params.get("search", "").strip()

        filtered_qs = qs
        if stage_filter and stage_filter in STAGE_STATUS_MAP:
            filtered_qs = filtered_qs.filter(status__in=STAGE_STATUS_MAP[stage_filter])
        elif status_filter:
            filtered_qs = filtered_qs.filter(status=status_filter)

        if search_query:
            filtered_qs = filtered_qs.filter(
                Q(order_number__icontains=search_query) |
                Q(customer_name__icontains=search_query) |
                Q(customer_phone__icontains=search_query) |
                Q(delivery_address__icontains=search_query)
            )

        results = [_serialize_fulfillment_order(o) for o in filtered_qs]
        return Response({
            "kpis": kpi_counts,
            "count": len(results),
            "results": results,
        }, status=status.HTTP_200_OK)


class RetailFulfillmentStatusAPIView(APIView):
    """
    PATCH /api/retail/fulfillment/<order_id>/status/
    Updates an order's status enforcing the strict forward-only order state machine.
    Fires automated WhatsApp status notifications.
    """
    permission_classes = [IsAuthenticated]

    def patch(self, request, order_id):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=status.HTTP_403_FORBIDDEN)

        order = get_object_or_404(Order, pk=order_id, company=company)
        new_status = (request.data.get("status") or "").strip().lower()
        if not new_status:
            return Response({"detail": "Field 'status' is required."}, status=status.HTTP_400_BAD_REQUEST)

        valid_choices = {c[0] for c in Order.STATUS_CHOICES}
        if new_status not in valid_choices:
            return Response({
                "detail": f"Invalid status '{new_status}'. Allowed: {sorted(list(valid_choices))}"
            }, status=status.HTTP_400_BAD_REQUEST)

        # Enforce forward-only transition
        if not is_valid_order_transition(order.status, new_status):
            return Response({
                "detail": (
                    f"Invalid status transition from '{order.status}' to '{new_status}'. "
                    f"Allowed next: {list(get_allowed_next_statuses(order.status))}"
                )
            }, status=status.HTTP_400_BAD_REQUEST)

        old_status = order.status
        order.status = new_status

        # Optional notes or assignment updates
        if "notes" in request.data:
            order.notes = str(request.data.get("notes") or "").strip()

        order.save()

        # Fire automated WhatsApp notification
        notification_result = None
        if old_status != new_status and order.customer_phone:
            try:
                notification_result = send_status_notification(
                    company=company,
                    customer_phone=order.customer_phone,
                    entity_type="order",
                    reference_id=order.order_number,
                    new_status=new_status,
                    reason=order.notes,
                    previous_status=old_status,
                )
            except Exception as e:
                logger.warning("Failed to dispatch WhatsApp notification for order %s: %s", order.order_number, e)

        # Auto-complete linked exchange requests if delivered
        if new_status == Order.STATUS_DELIVERED:
            complete_linked_exchanges_on_delivery(order, company=company)

        return Response({
            "detail": f"Order status updated from {old_status} to {new_status}.",
            "order": _serialize_fulfillment_order(order),
            "notification_sent": bool(notification_result),
        }, status=status.HTTP_200_OK)


class RetailReturnsAPIView(APIView):
    """
    GET /api/retail/returns/
    Lists returns and exchanges with KPI counts and status/type/search filtering.

    POST /api/retail/returns/
    Creates a new return or exchange request.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=status.HTTP_403_FORBIDDEN)

        qs = ReturnRequest.objects.filter(company=company).select_related("order")

        # KPI counts
        all_reqs = list(qs)
        kpi_counts = {
            "total": len(all_reqs),
            "pending": 0,
            "approved": 0,
            "rejected": 0,
            "completed": 0,
            "return_type": 0,
            "exchange_type": 0,
        }
        for r in all_reqs:
            if r.status in kpi_counts:
                kpi_counts[r.status] += 1
            if r.request_type == ReturnRequest.TYPE_RETURN:
                kpi_counts["return_type"] += 1
            elif r.request_type == ReturnRequest.TYPE_EXCHANGE:
                kpi_counts["exchange_type"] += 1

        # Apply filters
        status_filter = request.query_params.get("status", "").strip().lower()
        type_filter = request.query_params.get("request_type", "").strip().lower()
        search_query = request.query_params.get("search", "").strip()

        filtered_qs = qs
        if status_filter:
            filtered_qs = filtered_qs.filter(status=status_filter)
        if type_filter:
            filtered_qs = filtered_qs.filter(request_type=type_filter)
        if search_query:
            filtered_qs = filtered_qs.filter(
                Q(return_number__icontains=search_query) |
                Q(order_number__icontains=search_query) |
                Q(customer_name__icontains=search_query) |
                Q(customer_phone__icontains=search_query) |
                Q(item_summary__icontains=search_query) |
                Q(reason__icontains=search_query)
            )

        results = [_serialize_return_request(r) for r in filtered_qs]
        return Response({
            "kpis": kpi_counts,
            "count": len(results),
            "results": results,
        }, status=status.HTTP_200_OK)

    def post(self, request):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=status.HTTP_403_FORBIDDEN)

        data = request.data
        customer_phone = str(data.get("customer_phone") or "").strip()
        reason = str(data.get("reason") or "").strip()

        if not customer_phone:
            return Response({"detail": "Field 'customer_phone' is required."}, status=status.HTTP_400_BAD_REQUEST)
        if not reason:
            return Response({"detail": "Field 'reason' is required."}, status=status.HTTP_400_BAD_REQUEST)

        customer_name = str(data.get("customer_name") or "").strip()
        order_number = str(data.get("order_number") or "").strip()
        item_summary = str(data.get("item_summary") or "").strip()
        request_type = str(data.get("request_type") or ReturnRequest.TYPE_RETURN).strip().lower()
        staff_notes = str(data.get("staff_notes") or "").strip()

        if request_type not in (ReturnRequest.TYPE_RETURN, ReturnRequest.TYPE_EXCHANGE):
            request_type = ReturnRequest.TYPE_RETURN

        # Match existing order if order_number provided
        matched_order = None
        if order_number:
            matched_order = Order.objects.filter(company=company, order_number__iexact=order_number).first()
            if matched_order and not customer_name:
                customer_name = matched_order.customer_name

        ret = ReturnRequest.objects.create(
            company=company,
            order=matched_order,
            order_number=order_number,
            customer_name=customer_name,
            customer_phone=customer_phone,
            item_summary=item_summary,
            reason=reason,
            request_type=request_type,
            status=ReturnRequest.STATUS_PENDING,
            staff_notes=staff_notes,
        )

        return Response({
            "detail": f"{request_type.title()} request {ret.return_number} created successfully.",
            "return_request": _serialize_return_request(ret),
        }, status=status.HTTP_201_CREATED)


class RetailReturnStatusAPIView(APIView):
    """
    PATCH /api/retail/returns/<id>/status/
    Transitions return/exchange status forward:
      pending -> approved | rejected
      approved -> completed
    Sends automated WhatsApp notification to customer.
    """
    permission_classes = [IsAuthenticated]

    def patch(self, request, pk):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=status.HTTP_403_FORBIDDEN)

        ret = get_object_or_404(ReturnRequest, pk=pk, company=company)
        new_status = (request.data.get("status") or "").strip().lower()
        if not new_status:
            return Response({"detail": "Field 'status' is required."}, status=status.HTTP_400_BAD_REQUEST)

        allowed_next = ALLOWED_RETURN_TRANSITIONS.get(ret.status, set())
        if new_status not in allowed_next:
            return Response({
                "detail": (
                    f"Invalid status transition from '{ret.status}' to '{new_status}'. "
                    f"Allowed next: {list(allowed_next)}"
                )
            }, status=status.HTTP_400_BAD_REQUEST)

        old_status = ret.status
        ret.status = new_status

        reason_text = ""
        if "staff_notes" in request.data:
            ret.staff_notes = str(request.data.get("staff_notes") or "").strip()
            reason_text = ret.staff_notes
        if "reason" in request.data and not reason_text:
            reason_text = str(request.data.get("reason") or "").strip()

        # Auto-create Replacement Order on Exchange Approval
        if (
            ret.request_type == ReturnRequest.TYPE_EXCHANGE
            and new_status == ReturnRequest.STATUS_APPROVED
            and not ret.replacement_order
        ):
            delivery_addr = ""
            if ret.order and ret.order.delivery_address:
                delivery_addr = ret.order.delivery_address
            if not delivery_addr:
                delivery_addr = "Customer address (confirm via phone)"

            notes_msg = (
                f"🔄 EXCHANGE SWAP ({ret.return_number}): Deliver replacement item(s) "
                f"[{ret.item_summary or 'replacement item'}] and collect original/damaged item from customer."
            )

            replacement_order = Order.objects.create(
                company=company,
                status=Order.STATUS_CONFIRMED,
                customer_name=ret.customer_name or (ret.order.customer_name if ret.order else "Valued Customer"),
                customer_phone=ret.customer_phone or (ret.order.customer_phone if ret.order else ""),
                customer_email=ret.order.customer_email if ret.order else "",
                delivery_address=delivery_addr,
                subtotal=Decimal("0.00"),
                delivery_fee=Decimal("0.00"),
                total=Decimal("0.00"),
                notes=notes_msg,
                source="dashboard",
            )

            # Copy line items if available or create line item
            copied_items = False
            if ret.order and ret.order.items.exists():
                matching_items = []
                summary_lower = (ret.item_summary or "").lower()
                for oi in ret.order.items.all():
                    if summary_lower and (oi.item_name.lower() in summary_lower or summary_lower in oi.item_name.lower()):
                        matching_items.append(oi)
                target_items = matching_items if matching_items else list(ret.order.items.all())
                for oi in target_items:
                    OrderItem.objects.create(
                        order=replacement_order,
                        item=oi.item,
                        item_name=oi.item_name,
                        quantity=oi.quantity,
                        unit_price=Decimal("0.00"),
                        line_total=Decimal("0.00"),
                    )
                    copied_items = True

            if not copied_items:
                OrderItem.objects.create(
                    order=replacement_order,
                    item=None,
                    item_name=ret.item_summary or "Exchange Replacement Item",
                    quantity=Decimal("1.000"),
                    unit_price=Decimal("0.00"),
                    line_total=Decimal("0.00"),
                )

            ret.replacement_order = replacement_order

        ret.save()

        # Fire WhatsApp notification
        notification_result = None
        if ret.customer_phone:
            try:
                notification_result = send_status_notification(
                    company=company,
                    customer_phone=ret.customer_phone,
                    entity_type=ret.request_type,
                    reference_id=ret.return_number,
                    new_status=new_status,
                    reason=reason_text or ret.reason,
                    previous_status=old_status,
                    replacement_order_number=(
                        ret.replacement_order.order_number if ret.replacement_order else None
                    ),
                )
            except Exception as e:
                logger.warning("Failed to dispatch WhatsApp notification for return %s: %s", ret.return_number, e)

        return Response({
            "detail": f"Return request status updated from {old_status} to {new_status}.",
            "return_request": _serialize_return_request(ret),
            "replacement_order_number": ret.replacement_order.order_number if ret.replacement_order else None,
            "notification_sent": bool(notification_result),
        }, status=status.HTTP_200_OK)


class RetailInventoryAlertsAPIView(APIView):
    """
    GET /api/retail/inventory-alerts/
    Returns items with low stock (<= 10 or <= low_stock_threshold) and out of stock (<= 0).
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=status.HTTP_403_FORBIDDEN)

        items = CatalogItem.objects.filter(company=company).select_related("inventory", "category")

        low_stock_items = []
        out_of_stock_items = []

        for item in items:
            inv = getattr(item, "inventory", None)
            if inv is None:
                # If no inventory record, check is_available
                if not item.is_available:
                    out_of_stock_items.append({
                        "id": item.id,
                        "name": item.name,
                        "sku": item.sku,
                        "brand": item.brand,
                        "category": item.category.name if item.category else "",
                        "price": str(item.price),
                        "stock_quantity": 0,
                        "threshold": 5,
                        "is_available": item.is_available,
                    })
                continue

            if inv.is_unlimited:
                continue

            qty = float(inv.quantity)
            threshold = float(inv.low_stock_threshold or 10)

            item_data = {
                "id": item.id,
                "name": item.name,
                "sku": item.sku,
                "brand": item.brand,
                "category": item.category.name if item.category else "",
                "price": str(item.price),
                "stock_quantity": qty,
                "threshold": threshold,
                "is_available": item.is_available,
            }

            if qty <= 0 or not item.is_available:
                out_of_stock_items.append(item_data)
            elif qty <= threshold or qty <= 10:
                low_stock_items.append(item_data)

        total_alerts = len(low_stock_items) + len(out_of_stock_items)
        return Response({
            "kpis": {
                "total_alerts": total_alerts,
                "low_stock_count": len(low_stock_items),
                "out_of_stock_count": len(out_of_stock_items),
            },
            "low_stock": low_stock_items,
            "out_of_stock": out_of_stock_items,
        }, status=status.HTTP_200_OK)


# ============================================================================
# Retail Vertical Part 1: Products & Variants, Atomic POS & Orders, Returns,
# and Customers 360° APIs (Strictly Multi-Tenant Isolated via Company)
# ============================================================================

import re
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from companies.models import Company
from operations.models import (
    RetailCustomer,
    RetailOrder,
    RetailOrderItem,
    RetailProduct,
    RetailReturn,
    RetailVariant,
)


def _retail_normalize_phone(phone: str) -> str:
    digits = "".join(ch for ch in str(phone or "") if ch.isdigit())
    return digits[-10:] if len(digits) >= 10 else digits


def _retail_normalize_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(name or "").strip().lower()).strip()


def _next_retail_code(company, model_cls, field_name: str, prefix: str, start: int = 1001) -> str:
    codes = model_cls.objects.filter(company=company).values_list(field_name, flat=True)
    max_num = start - 1
    up_prefix = prefix.upper()
    for c in codes:
        raw = str(c or "").strip()
        if raw.upper().startswith(up_prefix):
            tail = raw[len(prefix):].lstrip("-")
            if tail.isdigit():
                max_num = max(max_num, int(tail))
    return f"{prefix}-{max_num + 1}"


def _sync_product_variant_stock(product: RetailProduct) -> int:
    """Keeps parent RetailProduct.stock_qty synchronized to active variants when has_variants=True."""
    if not product.has_variants:
        return int(product.stock_qty or 0)
    total = (
        RetailVariant.objects.filter(product=product, is_active=True)
        .aggregate(s=Sum("stock_qty"))
        .get("s")
        or 0
    )
    if product.stock_qty != int(total):
        product.stock_qty = int(total)
        product.save(update_fields=["stock_qty", "updated_at"])
    return int(total)


def _variant_label(v: RetailVariant) -> str:
    parts = [p for p in (v.size, v.color, v.spec_label) if str(p or "").strip()]
    return " / ".join(parts) if parts else v.variant_sku


def _serialize_retail_variant(v: RetailVariant, product_selling_price: Decimal = None) -> dict:
    eff_price = v.price_override if v.price_override is not None else product_selling_price
    return {
        "id": v.id,
        "product_id": v.product_id,
        "variant_sku": v.variant_sku,
        "size": v.size or "",
        "color": v.color or "",
        "spec_label": v.spec_label or "",
        "label": _variant_label(v),
        "price_override": float(v.price_override) if v.price_override is not None else None,
        "effective_price": float(eff_price or 0),
        "stock_qty": int(v.stock_qty or 0),
        "is_active": bool(v.is_active),
    }


def _serialize_retail_product(prod: RetailProduct) -> dict:
    variants_list = [v for v in prod.variants.all() if v.is_active]
    if prod.has_variants or variants_list:
        eff_stock = sum(int(v.stock_qty or 0) for v in variants_list)
    else:
        eff_stock = int(prod.stock_qty or 0)
    thresh = int(prod.low_stock_threshold or 0)
    return {
        "id": prod.id,
        "sku": prod.sku,
        "name": prod.name,
        "brand": prod.brand or "",
        "category": prod.category,
        "category_label": prod.get_category_display(),
        "description": prod.description or "",
        "cost_price": float(prod.cost_price or 0),
        "selling_price": float(prod.selling_price or 0),
        "tax_percent": float(prod.tax_percent or 0),
        "stock_qty": int(prod.stock_qty or 0),
        "effective_stock": eff_stock,
        "low_stock_threshold": thresh,
        "is_low_stock": eff_stock <= thresh,
        "is_out_of_stock": eff_stock <= 0,
        "barcode": prod.barcode or "",
        "has_variants": bool(prod.has_variants or len(variants_list) > 0),
        "is_active": bool(prod.is_active),
        "variants": [_serialize_retail_variant(v, prod.selling_price) for v in variants_list],
        "created_at": prod.created_at.isoformat() if prod.created_at else None,
        "updated_at": prod.updated_at.isoformat() if prod.updated_at else None,
    }


def _serialize_retail_order(order: RetailOrder) -> dict:
    items = [
        {
            "id": oi.id,
            "product_id": oi.product_id,
            "variant_id": oi.variant_id,
            "item_title": oi.item_title,
            "variant_label": oi.variant_label or "",
            "quantity": int(oi.quantity or 0),
            "unit_price": float(oi.unit_price or 0),
            "cost_price": float(oi.cost_price or 0),
            "line_total": float(oi.line_total or 0),
        }
        for oi in order.items.all()
    ]
    returns_list = [
        {
            "id": r.id,
            "return_number": r.return_number,
            "reason": r.reason or "",
            "refund_amount": float(r.refund_amount or 0),
            "restock_items": bool(r.restock_items),
            "status": r.status,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in order.returns.all()
    ]
    return {
        "id": order.id,
        "order_number": order.order_number,
        "customer_id": order.customer_id,
        "customer_code": order.customer.customer_code if order.customer else "",
        "customer_name": order.customer_name,
        "customer_phone": order.customer_phone or "",
        "order_type": order.order_type,
        "order_type_label": order.get_order_type_display(),
        "source": order.source,
        "source_label": order.get_source_display(),
        "delivery_address": order.delivery_address or "",
        "subtotal": float(order.subtotal or 0),
        "discount_amount": float(order.discount_amount or 0),
        "tax_amount": float(order.tax_amount or 0),
        "total_amount": float(order.total_amount or 0),
        "amount_paid": float(order.amount_paid or 0),
        "payment_method": order.payment_method,
        "payment_method_label": order.get_payment_method_display(),
        "payment_status": order.payment_status,
        "payment_status_label": order.get_payment_status_display(),
        "status": order.status,
        "status_label": order.get_status_display(),
        "notes": order.notes or "",
        "items": items,
        "items_count": sum(i["quantity"] for i in items),
        "returns": returns_list,
        "created_at": order.created_at.isoformat() if order.created_at else None,
        "updated_at": order.updated_at.isoformat() if order.updated_at else None,
    }


def _serialize_retail_customer(cust: RetailCustomer, orders_count: int = None, returns_count: int = None, total_spent: float = None, last_order_date: str = None) -> dict:
    return {
        "id": cust.id,
        "customer_code": cust.customer_code,
        "full_name": cust.full_name,
        "phone": cust.phone,
        "email": cust.email or "",
        "city": cust.city or "",
        "address": cust.address or "",
        "loyalty_points": int(cust.loyalty_points or 0),
        "notes": cust.notes or "",
        "orders_count": orders_count if orders_count is not None else 0,
        "returns_count": returns_count if returns_count is not None else 0,
        "total_spent": round(float(total_spent or 0), 2),
        "last_order_date": last_order_date,
        "created_at": cust.created_at.isoformat() if cust.created_at else None,
        "updated_at": cust.updated_at.isoformat() if cust.updated_at else None,
    }


class RetailStockError(ValueError):
    """Structured exception raised when Retail POS/Order stock validation fails."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "insufficient_stock",
        product_id: Optional[int] = None,
        variant_id: Optional[int] = None,
        item_name: str = "",
        requested_qty: int = 0,
        available_qty: int = 0,
    ):
        super().__init__(message)
        self.message = message
        self.code = code
        self.product_id = product_id
        self.variant_id = variant_id
        self.item_name = item_name
        self.requested_qty = int(requested_qty or 0)
        self.available_qty = int(available_qty or 0)

    def to_dict(self) -> dict:
        return {
            "detail": self.message,
            "error": self.message,
            "code": self.code,
            "product_id": self.product_id,
            "variant_id": self.variant_id,
            "item_name": self.item_name,
            "requested_qty": self.requested_qty,
            "available_qty": self.available_qty,
        }


def find_or_create_retail_customer(
    *,
    company,
    full_name: str,
    phone: str,
    address: str = "",
    email: str = "",
    city: str = "",
) -> Optional[RetailCustomer]:
    """
    Matches an existing RetailCustomer ONLY when BOTH normalized phone (`03xx`/`+923xx`)
    AND normalized case-insensitive `full_name` match, creating separate RCUS codes when
    multiple shoppers share the same phone number.
    """
    clean_name = str(full_name or "").strip()[:255]
    clean_phone = str(phone or "").strip()[:50]
    if not company or not clean_phone:
        return None

    norm_phone = _retail_normalize_phone(clean_phone)
    norm_name = _retail_normalize_name(clean_name)

    def _find_match():
        for c in RetailCustomer.objects.filter(company=company).only("id", "full_name", "phone", "address", "email", "city"):
            phone_ok = (c.phone == clean_phone) or (norm_phone and _retail_normalize_phone(c.phone) == norm_phone)
            if not phone_ok:
                continue
            if not norm_name or _retail_normalize_name(c.full_name) == norm_name:
                return RetailCustomer.objects.get(pk=c.pk)
        return None

    existing = _find_match()
    if existing:
        upd = []
        if address and not existing.address:
            existing.address = str(address).strip()
            upd.append("address")
        if email and not existing.email:
            existing.email = str(email).strip()
            upd.append("email")
        if city and not existing.city:
            existing.city = str(city).strip()[:100]
            upd.append("city")
        if upd:
            existing.save(update_fields=upd + ["updated_at"])
        return existing

    if not clean_name:
        return None

    with transaction.atomic():
        Company.objects.select_for_update().get(pk=company.pk)
        recheck = _find_match()
        if recheck:
            return recheck
        code = _next_retail_code(company, RetailCustomer, "customer_code", "RCUS", start=1001)
        return RetailCustomer.objects.create(
            company=company,
            customer_code=code,
            full_name=clean_name,
            phone=clean_phone,
            email=str(email or "").strip(),
            city=str(city or "").strip()[:100],
            address=str(address or "").strip(),
        )


def create_retail_order_atomic(
    *,
    company,
    items: list,
    customer_name: str,
    customer_phone: str = "",
    customer_id: Optional[int] = None,
    order_type: str = RetailOrder.TYPE_POS_WALKIN,
    source: str = RetailOrder.SOURCE_POS,
    delivery_address: str = "",
    discount_amount=0,
    payment_method: str = RetailOrder.PAY_CASH,
    payment_status: Optional[str] = None,
    amount_paid=None,
    status_val: Optional[str] = None,
    notes: str = "",
) -> RetailOrder:
    """
    Atomically validates live stock on RetailVariant/RetailProduct inside `transaction.atomic()`
    using `select_for_update()`, deducts stock, computes subtotal/discount/tax/total, awards
    loyalty points on paid orders, and creates RetailOrder + RetailOrderItem rows.
    """
    if not items or not isinstance(items, list):
        raise RetailStockError("Please add at least one product to the order.", code="empty_items")

    clean_cust_name = str(customer_name or "").strip()[:255] or "Walk-in Customer"
    clean_cust_phone = str(customer_phone or "").strip()[:50]

    valid_otype = {c[0] for c in RetailOrder.ORDER_TYPE_CHOICES}
    otype = order_type if order_type in valid_otype else RetailOrder.TYPE_POS_WALKIN

    valid_src = {c[0] for c in RetailOrder.SOURCE_CHOICES}
    src = source if source in valid_src else RetailOrder.SOURCE_POS

    valid_pm = {c[0] for c in RetailOrder.PAYMENT_METHOD_CHOICES}
    pm = payment_method if payment_method in valid_pm else RetailOrder.PAY_CASH

    default_status = RetailOrder.STATUS_DELIVERED if otype == RetailOrder.TYPE_POS_WALKIN else RetailOrder.STATUS_PENDING
    valid_st = {c[0] for c in RetailOrder.STATUS_CHOICES}
    st = status_val if status_val in valid_st else default_status

    try:
        discount_dec = max(Decimal("0.00"), Decimal(str(discount_amount or 0)))
    except Exception:
        discount_dec = Decimal("0.00")

    with transaction.atomic():
        Company.objects.select_for_update().get(pk=company.pk)

        subtotal = Decimal("0.00")
        tax_total = Decimal("0.00")
        prepared_lines = []
        products_to_sync = set()

        for raw in items:
            if not isinstance(raw, dict):
                raise RetailStockError("Invalid line item format.", code="invalid_item")
            prod_id = raw.get("product_id") or raw.get("product")
            variant_id = raw.get("variant_id") or raw.get("variant")
            try:
                qty = int(raw.get("quantity") or 0)
            except (TypeError, ValueError):
                qty = 0
            if qty <= 0:
                raise RetailStockError("Quantity must be greater than zero.", code="invalid_quantity")

            prod = None
            if prod_id:
                prod = RetailProduct.objects.select_for_update().filter(
                    pk=prod_id, company=company, is_active=True
                ).first()
            if not prod and variant_id:
                v_probe = RetailVariant.objects.filter(pk=variant_id, company=company, is_active=True).first()
                if v_probe:
                    prod = RetailProduct.objects.select_for_update().filter(
                        pk=v_probe.product_id, company=company, is_active=True
                    ).first()
            if not prod:
                raise RetailStockError("Selected product was not found in this store.", code="product_not_found")

            variant = None
            active_variants = list(RetailVariant.objects.select_for_update().filter(product=prod, company=company, is_active=True).order_by("id"))
            if variant_id:
                variant = next((v for v in active_variants if str(v.id) == str(variant_id)), None)
                if not variant:
                    raise RetailStockError(
                        f"Selected variant for {prod.name} was not found.",
                        code="variant_not_found",
                        product_id=prod.id,
                    )
            elif prod.has_variants or active_variants:
                if len(active_variants) == 1:
                    variant = active_variants[0]
                elif len(active_variants) > 1:
                    raise RetailStockError(
                        f"Please select a variant (Size/Color/Spec) for {prod.name}.",
                        code="variant_required",
                        product_id=prod.id,
                        item_name=prod.name,
                    )

            if variant is not None:
                avail = int(variant.stock_qty or 0)
                v_label = _variant_label(variant)
                if avail < qty:
                    raise RetailStockError(
                        f"Insufficient stock for {prod.name} ({v_label}): requested {qty}, only {avail} left.",
                        code="insufficient_stock",
                        product_id=prod.id,
                        variant_id=variant.id,
                        item_name=f"{prod.name} ({v_label})",
                        requested_qty=qty,
                        available_qty=avail,
                    )
                variant.stock_qty = avail - qty
                variant.save(update_fields=["stock_qty"])
                products_to_sync.add(prod.id)
                unit_price = variant.price_override if variant.price_override is not None else prod.selling_price
                item_title = prod.name
            else:
                avail = int(prod.stock_qty or 0)
                v_label = ""
                if avail < qty:
                    raise RetailStockError(
                        f"Insufficient stock for {prod.name}: requested {qty}, only {avail} left.",
                        code="insufficient_stock",
                        product_id=prod.id,
                        item_name=prod.name,
                        requested_qty=qty,
                        available_qty=avail,
                    )
                prod.stock_qty = avail - qty
                prod.save(update_fields=["stock_qty", "updated_at"])
                unit_price = prod.selling_price
                item_title = prod.name

            if raw.get("unit_price") not in (None, ""):
                try:
                    unit_price = max(Decimal("0.00"), Decimal(str(raw["unit_price"])))
                except Exception:
                    pass

            line_total = (Decimal(qty) * Decimal(unit_price)).quantize(Decimal("0.01"))
            subtotal += line_total
            tax_pct = Decimal(prod.tax_percent or 0)
            if tax_pct > 0:
                tax_total += (line_total * tax_pct / Decimal("100")).quantize(Decimal("0.01"))

            prepared_lines.append({
                "product": prod,
                "variant": variant,
                "item_title": item_title,
                "variant_label": v_label,
                "quantity": qty,
                "unit_price": unit_price,
                "cost_price": prod.cost_price or Decimal("0.00"),
                "line_total": line_total,
            })

        for pid in products_to_sync:
            p_sync = RetailProduct.objects.get(pk=pid)
            _sync_product_variant_stock(p_sync)

        discount_capped = min(discount_dec, subtotal)
        total_amount = max(Decimal("0.00"), (subtotal - discount_capped + tax_total).quantize(Decimal("0.01")))

        valid_pstat = {c[0] for c in RetailOrder.PAYMENT_STATUS_CHOICES}
        if payment_status in valid_pstat:
            pstat = payment_status
        else:
            pstat = RetailOrder.PAY_STATUS_PAID if (otype == RetailOrder.TYPE_POS_WALKIN and pm != RetailOrder.PAY_COD) else RetailOrder.PAY_STATUS_UNPAID

        if amount_paid not in (None, ""):
            try:
                paid_dec = max(Decimal("0.00"), Decimal(str(amount_paid)))
            except Exception:
                paid_dec = total_amount if pstat == RetailOrder.PAY_STATUS_PAID else Decimal("0.00")
        else:
            paid_dec = total_amount if pstat == RetailOrder.PAY_STATUS_PAID else Decimal("0.00")

        linked_customer = None
        if customer_id:
            linked_customer = RetailCustomer.objects.select_for_update().filter(pk=customer_id, company=company).first()
        if linked_customer is None and clean_cust_phone:
            linked_customer = find_or_create_retail_customer(
                company=company,
                full_name=clean_cust_name,
                phone=clean_cust_phone,
                address=delivery_address,
            )

        if linked_customer is not None and pstat == RetailOrder.PAY_STATUS_PAID:
            earned_pts = int(total_amount // Decimal("100"))
            if earned_pts > 0:
                linked_customer.loyalty_points = int(linked_customer.loyalty_points or 0) + earned_pts
                linked_customer.save(update_fields=["loyalty_points", "updated_at"])

        order_num = _next_retail_code(company, RetailOrder, "order_number", "ORD-R", start=1001)
        order = RetailOrder.objects.create(
            company=company,
            order_number=order_num,
            customer=linked_customer,
            customer_name=linked_customer.full_name if (linked_customer and clean_cust_name == "Walk-in Customer") else clean_cust_name,
            customer_phone=clean_cust_phone or (linked_customer.phone if linked_customer else ""),
            order_type=otype,
            source=src,
            delivery_address=str(delivery_address or "").strip(),
            subtotal=subtotal.quantize(Decimal("0.01")),
            discount_amount=discount_capped.quantize(Decimal("0.01")),
            tax_amount=tax_total.quantize(Decimal("0.01")),
            total_amount=total_amount,
            amount_paid=paid_dec.quantize(Decimal("0.01")),
            payment_method=pm,
            payment_status=pstat,
            status=st,
            notes=str(notes or "").strip(),
        )

        for ln in prepared_lines:
            RetailOrderItem.objects.create(order=order, **ln)

    return RetailOrder.objects.select_related("customer").prefetch_related("items", "returns").get(pk=order.pk)


def restore_retail_order_stock_atomic(company, order: RetailOrder):
    """Restores variant/product stock quantities for every item on `order` atomically."""
    with transaction.atomic():
        Company.objects.select_for_update().get(pk=company.pk)
        items = list(order.items.all())
        products_to_sync = set()
        for oi in items:
            if oi.variant_id:
                var = RetailVariant.objects.select_for_update().filter(pk=oi.variant_id, company=company).first()
                if var:
                    var.stock_qty = int(var.stock_qty or 0) + int(oi.quantity or 0)
                    var.save(update_fields=["stock_qty"])
                    products_to_sync.add(var.product_id)
            elif oi.product_id:
                prod = RetailProduct.objects.select_for_update().filter(pk=oi.product_id, company=company).first()
                if prod:
                    prod.stock_qty = int(prod.stock_qty or 0) + int(oi.quantity or 0)
                    prod.save(update_fields=["stock_qty", "updated_at"])
        for pid in products_to_sync:
            p_sync = RetailProduct.objects.filter(pk=pid, company=company).first()
            if p_sync:
                _sync_product_variant_stock(p_sync)


class RetailProductListCreateAPIView(APIView):
    """GET / POST /api/operations/retail/products/"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)

        qs = (
            RetailProduct.objects.filter(company=company, is_active=True)
            .prefetch_related("variants")
            .order_by("name", "id")
        )
        all_products = list(qs)

        total_skus = len(all_products)
        total_stock_units = 0
        low_stock_count = 0
        out_of_stock_count = 0
        catalog_retail_value = Decimal("0.00")

        serialized_all = []
        for prod in all_products:
            ser = _serialize_retail_product(prod)
            eff = ser["effective_stock"]
            total_stock_units += eff
            if ser["is_out_of_stock"]:
                out_of_stock_count += 1
            if ser["is_low_stock"]:
                low_stock_count += 1
            if ser["variants"]:
                for v in ser["variants"]:
                    catalog_retail_value += Decimal(str(v["effective_price"])) * Decimal(int(v["stock_qty"]))
            else:
                catalog_retail_value += Decimal(str(ser["selling_price"])) * Decimal(eff)
            serialized_all.append(ser)

        cat = str(request.query_params.get("category") or "").strip().lower()
        search = str(request.query_params.get("search") or "").strip().lower()
        low_only = str(request.query_params.get("low_stock") or "").strip().lower() in ("1", "true", "yes")

        filtered = serialized_all
        if cat and cat != "all":
            filtered = [p for p in filtered if p["category"] == cat]
        if low_only:
            filtered = [p for p in filtered if p["is_low_stock"]]
        if search:
            filtered = [
                p for p in filtered
                if search in p["name"].lower()
                or search in p["sku"].lower()
                or search in p["brand"].lower()
                or search in p["barcode"].lower()
                or any(search in v["variant_sku"].lower() or search in v["label"].lower() for v in p["variants"])
            ]

        return Response({
            "count": len(filtered),
            "summary": {
                "total_skus": total_skus,
                "total_stock_units": total_stock_units,
                "low_stock_count": low_stock_count,
                "out_of_stock_count": out_of_stock_count,
                "catalog_retail_value": float(catalog_retail_value.quantize(Decimal("0.01"))),
            },
            "results": filtered,
        }, status=200)

    def post(self, request):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)

        name = str(request.data.get("name") or "").strip()
        if not name:
            return Response({"name": "Product name is required."}, status=400)

        valid_cats = {c[0] for c in RetailProduct.CATEGORY_CHOICES}
        cat = str(request.data.get("category") or RetailProduct.CAT_OTHER).strip().lower()
        if cat not in valid_cats:
            cat = RetailProduct.CAT_OTHER

        variants_payload = request.data.get("variants") or []
        has_variants = bool(request.data.get("has_variants")) or (isinstance(variants_payload, list) and len(variants_payload) > 0)

        try:
            with transaction.atomic():
                Company.objects.select_for_update().get(pk=company.pk)
                raw_sku = str(request.data.get("sku") or "").strip()[:60]
                sku = raw_sku or _next_retail_code(company, RetailProduct, "sku", "RTL", start=1001)
                if RetailProduct.objects.filter(company=company, sku=sku).exists():
                    return Response({"sku": f"SKU '{sku}' already exists in this store."}, status=400)

                prod = RetailProduct.objects.create(
                    company=company,
                    sku=sku,
                    name=name[:255],
                    brand=str(request.data.get("brand") or "").strip()[:120],
                    category=cat,
                    description=str(request.data.get("description") or "").strip(),
                    cost_price=Decimal(str(request.data.get("cost_price") or 0)),
                    selling_price=Decimal(str(request.data.get("selling_price") or 0)),
                    tax_percent=Decimal(str(request.data.get("tax_percent") or 0)),
                    stock_qty=max(0, int(request.data.get("stock_qty") or 0)),
                    low_stock_threshold=max(0, int(request.data.get("low_stock_threshold") or 5)),
                    barcode=str(request.data.get("barcode") or "").strip()[:80],
                    has_variants=has_variants,
                    is_active=True,
                )

                if isinstance(variants_payload, list) and variants_payload:
                    for idx, vraw in enumerate(variants_payload, start=1):
                        if not isinstance(vraw, dict):
                            continue
                        vsku = str(vraw.get("variant_sku") or "").strip()[:80] or f"{sku}-V{idx}"
                        price_ov = vraw.get("price_override")
                        RetailVariant.objects.create(
                            company=company,
                            product=prod,
                            variant_sku=vsku,
                            size=str(vraw.get("size") or "").strip()[:40],
                            color=str(vraw.get("color") or "").strip()[:40],
                            spec_label=str(vraw.get("spec_label") or "").strip()[:80],
                            price_override=Decimal(str(price_ov)) if price_ov not in (None, "") else None,
                            stock_qty=max(0, int(vraw.get("stock_qty") or 0)),
                            is_active=True,
                        )
                    _sync_product_variant_stock(prod)
        except Exception as exc:
            return Response({"detail": str(exc)}, status=400)

        prod = RetailProduct.objects.prefetch_related("variants").get(pk=prod.pk)
        return Response(_serialize_retail_product(prod), status=201)


class RetailProductDetailAPIView(APIView):
    """GET / PATCH / DELETE /api/operations/retail/products/<pk>/"""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk: int):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)
        prod = get_object_or_404(RetailProduct.objects.prefetch_related("variants"), pk=pk, company=company)
        return Response(_serialize_retail_product(prod), status=200)

    def patch(self, request, pk: int):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)
        prod = get_object_or_404(RetailProduct, pk=pk, company=company)

        with transaction.atomic():
            prod = RetailProduct.objects.select_for_update().get(pk=pk, company=company)

            # Quick stock adjustment support (`stock_delta`, optional `variant_id`)
            if "stock_delta" in request.data and request.data.get("stock_delta") not in (None, ""):
                try:
                    delta = int(request.data.get("stock_delta"))
                except (TypeError, ValueError):
                    return Response({"stock_delta": "Invalid stock delta."}, status=400)
                vid = request.data.get("variant_id")
                if vid:
                    var = RetailVariant.objects.select_for_update().filter(pk=vid, product=prod, company=company).first()
                    if not var:
                        return Response({"detail": "Variant not found."}, status=404)
                    var.stock_qty = max(0, int(var.stock_qty or 0) + delta)
                    var.save(update_fields=["stock_qty"])
                    _sync_product_variant_stock(prod)
                else:
                    prod.stock_qty = max(0, int(prod.stock_qty or 0) + delta)
                    prod.save(update_fields=["stock_qty", "updated_at"])
                prod = RetailProduct.objects.prefetch_related("variants").get(pk=prod.pk)
                return Response(_serialize_retail_product(prod), status=200)

            for field in ("name", "brand", "description", "barcode"):
                if field in request.data:
                    setattr(prod, field, str(request.data[field] or "").strip())
            if "sku" in request.data and str(request.data["sku"]).strip():
                new_sku = str(request.data["sku"]).strip()[:60]
                if new_sku != prod.sku and RetailProduct.objects.filter(company=company, sku=new_sku).exists():
                    return Response({"sku": f"SKU '{new_sku}' already exists."}, status=400)
                prod.sku = new_sku
            if "category" in request.data:
                cat = str(request.data["category"] or "").strip().lower()
                if cat in {c[0] for c in RetailProduct.CATEGORY_CHOICES}:
                    prod.category = cat
            for dec_field in ("cost_price", "selling_price", "tax_percent"):
                if dec_field in request.data and request.data[dec_field] not in (None, ""):
                    setattr(prod, dec_field, Decimal(str(request.data[dec_field])))
            if "stock_qty" in request.data and request.data["stock_qty"] not in (None, ""):
                prod.stock_qty = max(0, int(request.data["stock_qty"]))
            if "low_stock_threshold" in request.data and request.data["low_stock_threshold"] not in (None, ""):
                prod.low_stock_threshold = max(0, int(request.data["low_stock_threshold"]))
            if "has_variants" in request.data:
                prod.has_variants = bool(request.data["has_variants"])
            if "is_active" in request.data:
                prod.is_active = bool(request.data["is_active"])
            prod.save()

            if isinstance(request.data.get("variants"), list):
                kept_ids = []
                for idx, vraw in enumerate(request.data["variants"], start=1):
                    if not isinstance(vraw, dict):
                        continue
                    vid = vraw.get("id")
                    vsku = str(vraw.get("variant_sku") or "").strip()[:80] or f"{prod.sku}-V{idx}"
                    price_ov = vraw.get("price_override")
                    parsed_ov = Decimal(str(price_ov)) if price_ov not in (None, "") else None
                    if vid:
                        var = RetailVariant.objects.filter(pk=vid, product=prod, company=company).first()
                        if var:
                            var.variant_sku = vsku
                            var.size = str(vraw.get("size") or "").strip()[:40]
                            var.color = str(vraw.get("color") or "").strip()[:40]
                            var.spec_label = str(vraw.get("spec_label") or "").strip()[:80]
                            var.price_override = parsed_ov
                            var.stock_qty = max(0, int(vraw.get("stock_qty") or 0))
                            var.is_active = True
                            var.save()
                            kept_ids.append(var.id)
                            continue
                    var = RetailVariant.objects.create(
                        company=company,
                        product=prod,
                        variant_sku=vsku,
                        size=str(vraw.get("size") or "").strip()[:40],
                        color=str(vraw.get("color") or "").strip()[:40],
                        spec_label=str(vraw.get("spec_label") or "").strip()[:80],
                        price_override=parsed_ov,
                        stock_qty=max(0, int(vraw.get("stock_qty") or 0)),
                        is_active=True,
                    )
                    kept_ids.append(var.id)
                RetailVariant.objects.filter(product=prod, company=company).exclude(id__in=kept_ids).update(is_active=False)
                prod.has_variants = len(kept_ids) > 0
                prod.save(update_fields=["has_variants", "updated_at"])
                _sync_product_variant_stock(prod)

        prod = RetailProduct.objects.prefetch_related("variants").get(pk=prod.pk)
        return Response(_serialize_retail_product(prod), status=200)

    def delete(self, request, pk: int):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)
        prod = get_object_or_404(RetailProduct, pk=pk, company=company)
        prod.is_active = False
        prod.save(update_fields=["is_active", "updated_at"])
        return Response(status=204)


class RetailOrderListCreateAPIView(APIView):
    """GET / POST /api/operations/retail/orders/"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)

        all_orders = list(
            RetailOrder.objects.filter(company=company)
            .select_related("customer")
            .prefetch_related("items", "returns")
            .order_by("-created_at", "-id")
        )
        today = timezone.localdate()
        today_orders = [o for o in all_orders if o.created_at and timezone.localdate(o.created_at) == today]

        summary = {
            "total_orders": len(all_orders),
            "today_orders": len([o for o in today_orders if o.status != RetailOrder.STATUS_CANCELLED]),
            "today_revenue": round(
                sum(
                    float(o.total_amount or 0)
                    for o in today_orders
                    if o.status not in (RetailOrder.STATUS_CANCELLED, RetailOrder.STATUS_RETURNED)
                ),
                2,
            ),
            "pending_count": sum(1 for o in all_orders if o.status == RetailOrder.STATUS_PENDING),
            "confirmed_count": sum(1 for o in all_orders if o.status in (RetailOrder.STATUS_CONFIRMED, RetailOrder.STATUS_PACKED, RetailOrder.STATUS_DISPATCHED)),
            "delivered_count": sum(1 for o in all_orders if o.status == RetailOrder.STATUS_DELIVERED),
            "returned_count": sum(1 for o in all_orders if o.status == RetailOrder.STATUS_RETURNED),
        }

        status_f = str(request.query_params.get("status") or "").strip().lower()
        source_f = str(request.query_params.get("source") or "").strip().lower()
        pay_f = str(request.query_params.get("payment_status") or "").strip().lower()
        search = str(request.query_params.get("search") or "").strip().lower()

        filtered = all_orders
        if status_f and status_f != "all":
            filtered = [o for o in filtered if o.status == status_f]
        if source_f and source_f != "all":
            filtered = [o for o in filtered if o.source == source_f]
        if pay_f and pay_f != "all":
            filtered = [o for o in filtered if o.payment_status == pay_f]
        if search:
            filtered = [
                o for o in filtered
                if search in o.order_number.lower()
                or search in o.customer_name.lower()
                or search in (o.customer_phone or "").lower()
            ]

        return Response({
            "count": len(filtered),
            "summary": summary,
            "results": [_serialize_retail_order(o) for o in filtered[:250]],
        }, status=200)

    def post(self, request):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)

        try:
            order = create_retail_order_atomic(
                company=company,
                items=request.data.get("items") or [],
                customer_name=request.data.get("customer_name") or "Walk-in Customer",
                customer_phone=request.data.get("customer_phone") or "",
                customer_id=request.data.get("customer_id"),
                order_type=str(request.data.get("order_type") or RetailOrder.TYPE_POS_WALKIN).strip().lower(),
                source=str(request.data.get("source") or RetailOrder.SOURCE_POS).strip().lower(),
                delivery_address=request.data.get("delivery_address") or "",
                discount_amount=request.data.get("discount_amount") or 0,
                payment_method=str(request.data.get("payment_method") or RetailOrder.PAY_CASH).strip().lower(),
                payment_status=request.data.get("payment_status"),
                amount_paid=request.data.get("amount_paid"),
                status_val=request.data.get("status"),
                notes=request.data.get("notes") or "",
            )
        except RetailStockError as se:
            return Response(se.to_dict(), status=400)

        return Response(_serialize_retail_order(order), status=201)


class RetailOrderDetailAPIView(APIView):
    """GET / PATCH / DELETE /api/operations/retail/orders/<pk>/"""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk: int):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)
        order = get_object_or_404(
            RetailOrder.objects.select_related("customer").prefetch_related("items", "returns"),
            pk=pk,
            company=company,
        )
        return Response(_serialize_retail_order(order), status=200)

    def patch(self, request, pk: int):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)

        with transaction.atomic():
            order = get_object_or_404(RetailOrder.objects.select_for_update(), pk=pk, company=company)
            old_status = order.status
            old_pay_status = order.payment_status

            if "status" in request.data:
                new_status = str(request.data["status"] or "").strip().lower()
                if new_status not in {c[0] for c in RetailOrder.STATUS_CHOICES}:
                    return Response({"status": "Invalid order status."}, status=400)
                if new_status == RetailOrder.STATUS_CANCELLED and old_status not in (
                    RetailOrder.STATUS_CANCELLED, RetailOrder.STATUS_RETURNED
                ):
                    restore_retail_order_stock_atomic(company, order)
                order.status = new_status

            if "payment_status" in request.data:
                ps = str(request.data["payment_status"] or "").strip().lower()
                if ps in {c[0] for c in RetailOrder.PAYMENT_STATUS_CHOICES}:
                    order.payment_status = ps
                    if ps == RetailOrder.PAY_STATUS_PAID:
                        order.amount_paid = order.total_amount
                        if old_pay_status != RetailOrder.PAY_STATUS_PAID and order.customer_id:
                            cust = RetailCustomer.objects.select_for_update().filter(pk=order.customer_id, company=company).first()
                            if cust:
                                pts = int(Decimal(order.total_amount or 0) // Decimal("100"))
                                if pts > 0:
                                    cust.loyalty_points = int(cust.loyalty_points or 0) + pts
                                    cust.save(update_fields=["loyalty_points", "updated_at"])

            if "payment_method" in request.data:
                pm = str(request.data["payment_method"] or "").strip().lower()
                if pm in {c[0] for c in RetailOrder.PAYMENT_METHOD_CHOICES}:
                    order.payment_method = pm
            if "delivery_address" in request.data:
                order.delivery_address = str(request.data["delivery_address"] or "").strip()
            if "notes" in request.data:
                order.notes = str(request.data["notes"] or "").strip()
            order.save()

        order = RetailOrder.objects.select_related("customer").prefetch_related("items", "returns").get(pk=order.pk)
        return Response(_serialize_retail_order(order), status=200)

    def delete(self, request, pk: int):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)
        with transaction.atomic():
            order = get_object_or_404(RetailOrder.objects.select_for_update(), pk=pk, company=company)
            if order.status not in (RetailOrder.STATUS_CANCELLED, RetailOrder.STATUS_RETURNED):
                restore_retail_order_stock_atomic(company, order)
            order.delete()
        return Response(status=204)


class RetailOrderReturnAPIView(APIView):
    """POST /api/operations/retail/orders/<pk>/return/ — Process order return & optional atomic restock."""
    permission_classes = [IsAuthenticated]

    def post(self, request, pk: int):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)

        with transaction.atomic():
            Company.objects.select_for_update().get(pk=company.pk)
            order = get_object_or_404(RetailOrder.objects.select_for_update(), pk=pk, company=company)
            if order.status in (RetailOrder.STATUS_RETURNED, RetailOrder.STATUS_CANCELLED):
                return Response(
                    {"detail": f"Order {order.order_number} is already {order.status}."},
                    status=400,
                )

            restock_raw = request.data.get("restock_items", True)
            restock_items = restock_raw if isinstance(restock_raw, bool) else str(restock_raw).strip().lower() in ("1", "true", "yes")
            reason = str(request.data.get("reason") or "Customer return").strip()

            raw_refund = request.data.get("refund_amount")
            if raw_refund not in (None, ""):
                try:
                    refund_dec = max(Decimal("0.00"), min(Decimal(order.total_amount or 0), Decimal(str(raw_refund))))
                except Exception:
                    refund_dec = Decimal(order.total_amount or 0)
            else:
                refund_dec = Decimal(order.total_amount or 0)

            ret_num = _next_retail_code(company, RetailReturn, "return_number", "RET", start=1001)
            ret_obj = RetailReturn.objects.create(
                company=company,
                return_number=ret_num,
                order=order,
                reason=reason,
                refund_amount=refund_dec.quantize(Decimal("0.01")),
                restock_items=restock_items,
                status=RetailReturn.STATUS_PROCESSED,
            )

            if restock_items:
                restore_retail_order_stock_atomic(company, order)

            order.status = RetailOrder.STATUS_RETURNED
            order.payment_status = RetailOrder.PAY_STATUS_REFUNDED
            order.save(update_fields=["status", "payment_status", "updated_at"])

        order = RetailOrder.objects.select_related("customer").prefetch_related("items", "returns").get(pk=order.pk)
        return Response({
            "detail": f"Processed return {ret_obj.return_number} for {order.order_number}.",
            "return": {
                "id": ret_obj.id,
                "return_number": ret_obj.return_number,
                "order_id": order.id,
                "order_number": order.order_number,
                "reason": ret_obj.reason,
                "refund_amount": float(ret_obj.refund_amount),
                "restock_items": ret_obj.restock_items,
                "status": ret_obj.status,
                "created_at": ret_obj.created_at.isoformat() if ret_obj.created_at else None,
            },
            "order": _serialize_retail_order(order),
        }, status=201)


class RetailCustomerListCreateAPIView(APIView):
    """GET / POST /api/operations/retail/customers/"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)

        customers = list(RetailCustomer.objects.filter(company=company).order_by("-created_at", "-id"))
        orders = list(
            RetailOrder.objects.filter(company=company, customer__isnull=False)
            .prefetch_related("returns")
            .order_by("-created_at")
        )
        stats_by_cust = {}
        for o in orders:
            s = stats_by_cust.setdefault(o.customer_id, {
                "orders_count": 0,
                "returns_count": 0,
                "total_spent": 0.0,
                "last_order_date": None,
            })
            s["orders_count"] += 1
            if o.status == RetailOrder.STATUS_RETURNED or o.returns.exists():
                s["returns_count"] += max(1, o.returns.count())
            if o.status not in (RetailOrder.STATUS_CANCELLED, RetailOrder.STATUS_RETURNED):
                s["total_spent"] += float(o.total_amount or 0)
            if s["last_order_date"] is None and o.created_at:
                s["last_order_date"] = timezone.localdate(o.created_at).isoformat()

        results_all = [
            _serialize_retail_customer(
                c,
                orders_count=stats_by_cust.get(c.id, {}).get("orders_count", 0),
                returns_count=stats_by_cust.get(c.id, {}).get("returns_count", 0),
                total_spent=stats_by_cust.get(c.id, {}).get("total_spent", 0.0),
                last_order_date=stats_by_cust.get(c.id, {}).get("last_order_date"),
            )
            for c in customers
        ]

        summary = {
            "total_customers": len(results_all),
            "repeat_customers": sum(1 for r in results_all if r["orders_count"] >= 2),
            "total_loyalty_points": sum(r["loyalty_points"] for r in results_all),
        }

        search = str(request.query_params.get("search") or "").strip().lower()
        filtered = results_all
        if search:
            filtered = [
                r for r in results_all
                if search in r["full_name"].lower()
                or search in r["phone"].lower()
                or search in r["customer_code"].lower()
                or search in r["city"].lower()
            ]

        return Response({
            "count": len(filtered),
            "summary": summary,
            "results": filtered[:250],
        }, status=200)

    def post(self, request):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)

        full_name = str(request.data.get("full_name") or "").strip()
        phone = str(request.data.get("phone") or "").strip()
        if not full_name:
            return Response({"full_name": "Customer full name is required."}, status=400)
        if not phone:
            return Response({"phone": "Phone number is required."}, status=400)

        cust = find_or_create_retail_customer(
            company=company,
            full_name=full_name,
            phone=phone,
            address=str(request.data.get("address") or "").strip(),
            email=str(request.data.get("email") or "").strip(),
            city=str(request.data.get("city") or "").strip(),
        )
        if request.data.get("notes"):
            cust.notes = str(request.data["notes"]).strip()
            cust.save(update_fields=["notes", "updated_at"])
        return Response(_serialize_retail_customer(cust), status=201)


class RetailCustomerDetailAPIView(APIView):
    """GET (Customer 360°) / PATCH / DELETE /api/operations/retail/customers/<pk>/"""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk: int):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)
        cust = get_object_or_404(RetailCustomer, pk=pk, company=company)
        orders = list(
            RetailOrder.objects.filter(company=company, customer=cust)
            .select_related("customer")
            .prefetch_related("items", "returns")
            .order_by("-created_at", "-id")
        )
        returns = list(
            RetailReturn.objects.filter(company=company, order__customer=cust)
            .select_related("order")
            .order_by("-created_at", "-id")
        )
        total_spent = sum(
            float(o.total_amount or 0)
            for o in orders
            if o.status not in (RetailOrder.STATUS_CANCELLED, RetailOrder.STATUS_RETURNED)
        )
        last_dt = timezone.localdate(orders[0].created_at).isoformat() if orders and orders[0].created_at else None

        payload = _serialize_retail_customer(
            cust,
            orders_count=len(orders),
            returns_count=len(returns),
            total_spent=total_spent,
            last_order_date=last_dt,
        )
        payload["orders"] = [_serialize_retail_order(o) for o in orders]
        payload["returns"] = [
            {
                "id": r.id,
                "return_number": r.return_number,
                "order_id": r.order_id,
                "order_number": r.order.order_number if r.order else "",
                "reason": r.reason or "",
                "refund_amount": float(r.refund_amount or 0),
                "restock_items": bool(r.restock_items),
                "status": r.status,
                "created_at": r.created_at.isoformat() if r.created_at else None,
            }
            for r in returns
        ]
        return Response(payload, status=200)

    def patch(self, request, pk: int):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)
        cust = get_object_or_404(RetailCustomer, pk=pk, company=company)
        for f in ("full_name", "phone", "email", "city", "address", "notes"):
            if f in request.data:
                setattr(cust, f, str(request.data[f] or "").strip())
        if "loyalty_points" in request.data and request.data["loyalty_points"] not in (None, ""):
            cust.loyalty_points = max(0, int(request.data["loyalty_points"]))
        cust.save()
        return Response(_serialize_retail_customer(cust), status=200)

    def delete(self, request, pk: int):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)
        cust = get_object_or_404(RetailCustomer, pk=pk, company=company)
        cust.delete()
        return Response(status=204)


from datetime import datetime as _dt, timedelta as _td


def _retail_parse_date(val):
    if not val:
        return None
    if hasattr(val, "year"):
        return val
    try:
        return _dt.strptime(str(val).strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


class RetailDashboardLedgerAPIView(APIView):
    """
    GET /api/operations/retail/dashboard-ledger/?date=YYYY-MM-DD
    Bird's-Eye Daily Store Ledger & Cash Register snapshot strictly scoped to `request.user.company`.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)

        target_date = _retail_parse_date(request.query_params.get("date")) or timezone.localdate()

        orders = list(
            RetailOrder.objects.filter(company=company, created_at__date=target_date)
            .select_related("customer")
            .prefetch_related("items", "returns")
            .order_by("created_at", "id")
        )
        returns_today = list(
            RetailReturn.objects.filter(company=company, created_at__date=target_date)
            .select_related("order")
        )
        new_customers_today = RetailCustomer.objects.filter(
            company=company, created_at__date=target_date
        ).count()

        # Live Low-Stock Alerts across active products & variants
        products = list(
            RetailProduct.objects.filter(company=company, is_active=True)
            .prefetch_related("variants")
            .order_by("name", "id")
        )
        low_stock_candidates = []
        low_stock_skus_count = 0
        for p in products:
            thresh = int(p.low_stock_threshold or 0)
            active_vars = [v for v in p.variants.all() if v.is_active]
            if p.has_variants or active_vars:
                if any(int(v.stock_qty or 0) <= thresh for v in active_vars) or sum(int(v.stock_qty or 0) for v in active_vars) <= thresh:
                    low_stock_skus_count += 1
                for v in active_vars:
                    if int(v.stock_qty or 0) <= thresh:
                        low_stock_candidates.append({
                            "product_id": p.id,
                            "variant_id": v.id,
                            "sku": v.variant_sku,
                            "title": p.name,
                            "variant_label": _variant_label(v),
                            "stock_qty": int(v.stock_qty or 0),
                            "low_stock_threshold": thresh,
                        })
            else:
                if int(p.stock_qty or 0) <= thresh:
                    low_stock_skus_count += 1
                    low_stock_candidates.append({
                        "product_id": p.id,
                        "variant_id": None,
                        "sku": p.sku,
                        "title": p.name,
                        "variant_label": "",
                        "stock_qty": int(p.stock_qty or 0),
                        "low_stock_threshold": thresh,
                    })
        low_stock_candidates.sort(key=lambda x: (x["stock_qty"], x["title"], x["sku"]))

        orders_today = 0
        pending_dispatch_count = 0
        delivered_today_count = 0
        returned_orders_count = 0
        gross_sales_today = 0.0
        collected_today = 0.0
        pending_cod_or_unpaid = 0.0
        collection_by_method = {"cash": 0.0, "card": 0.0, "online": 0.0, "cod": 0.0}

        daily_ledger = []
        total_billed = 0.0
        total_collected = 0.0
        total_balance_due = 0.0

        for o in orders:
            is_cancelled = o.status == RetailOrder.STATUS_CANCELLED
            is_returned = o.status == RetailOrder.STATUS_RETURNED
            if not is_cancelled:
                orders_today += 1
            if o.status in (RetailOrder.STATUS_PENDING, RetailOrder.STATUS_CONFIRMED, RetailOrder.STATUS_PACKED):
                pending_dispatch_count += 1
            if o.status == RetailOrder.STATUS_DELIVERED:
                delivered_today_count += 1
            if is_returned:
                returned_orders_count += 1

            billed = 0.0 if is_cancelled else float(o.total_amount or 0)
            if is_cancelled or is_returned or o.payment_status == RetailOrder.PAY_STATUS_REFUNDED:
                paid = 0.0
            elif o.payment_status == RetailOrder.PAY_STATUS_PAID:
                paid = float(o.amount_paid if (o.amount_paid and float(o.amount_paid) > 0) else o.total_amount or 0)
            elif o.payment_status == RetailOrder.PAY_STATUS_PARTIAL:
                paid = float(o.amount_paid or 0)
            else:
                paid = 0.0

            due = 0.0 if (is_cancelled or is_returned) else max(0.0, billed - paid)

            if not is_cancelled:
                gross_sales_today += billed
                collected_today += paid
                pending_cod_or_unpaid += due
                if paid > 0 and o.payment_method in collection_by_method:
                    collection_by_method[o.payment_method] = round(
                        collection_by_method[o.payment_method] + paid, 2
                    )

            total_billed += billed
            total_collected += paid
            total_balance_due += due

            local_dt = timezone.localtime(o.created_at) if o.created_at else None
            items_summary = ", ".join(
                f"{oi.quantity}x {oi.item_title}" + (f" ({oi.variant_label})" if oi.variant_label else "")
                for oi in o.items.all()
            )
            daily_ledger.append({
                "order_id": o.id,
                "time": local_dt.strftime("%I:%M %p").lstrip("0") if local_dt else "—",
                "order_number": o.order_number,
                "customer_code": o.customer.customer_code if o.customer else "",
                "customer_name": o.customer_name,
                "order_type": o.order_type,
                "order_type_label": o.get_order_type_display(),
                "source": o.source,
                "source_label": o.get_source_display(),
                "items_summary": items_summary or "—",
                "status": o.status,
                "status_label": o.get_status_display(),
                "billed_amount": round(billed, 2),
                "amount_paid": round(paid, 2),
                "balance_due": round(due, 2),
                "payment_method": o.payment_method,
                "payment_method_label": o.get_payment_method_display(),
                "payment_status": o.payment_status,
            })

        refunds_today = round(sum(float(r.refund_amount or 0) for r in returns_today), 2)
        returns_today_count = max(len(returns_today), returned_orders_count)

        return Response({
            "date": target_date.isoformat(),
            "today_summary": {
                "orders_today": orders_today,
                "pending_dispatch_count": pending_dispatch_count,
                "delivered_today_count": delivered_today_count,
                "returns_today_count": returns_today_count,
                "gross_sales_today": round(gross_sales_today, 2),
                "collected_today": round(collected_today, 2),
                "pending_cod_or_unpaid": round(pending_cod_or_unpaid, 2),
                "refunds_today": refunds_today,
                "collection_by_method": {k: round(v, 2) for k, v in collection_by_method.items()},
                "low_stock_skus_count": low_stock_skus_count,
                "new_customers_today": new_customers_today,
            },
            "low_stock_alerts": low_stock_candidates[:6],
            "daily_ledger": daily_ledger,
            "ledger_totals": {
                "total_rows": len(daily_ledger),
                "total_billed": round(total_billed, 2),
                "total_collected": round(total_collected, 2),
                "total_balance_due": round(total_balance_due, 2),
            },
        }, status=200)


class RetailReportsAPIView(APIView):
    """
    GET /api/operations/retail/reports/?period=7d|30d|90d
    Dedicated Historical Financial, Profit, Category & Top Products Analytics strictly scoped to company.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        company = _get_request_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)

        raw_period = str(request.query_params.get("period") or "30d").strip().lower()
        period_map = {"7d": 7, "30d": 30, "90d": 90}
        if raw_period not in period_map:
            raw_period = "30d"
        days = period_map[raw_period]

        end_date = timezone.localdate()
        start_date = end_date - _td(days=days - 1)

        orders = list(
            RetailOrder.objects.filter(
                company=company,
                created_at__date__gte=start_date,
                created_at__date__lte=end_date,
            )
            .exclude(status__in=[RetailOrder.STATUS_CANCELLED, RetailOrder.STATUS_RETURNED])
            .prefetch_related("items", "items__product")
            .order_by("created_at", "id")
        )
        returns_qs = list(
            RetailReturn.objects.filter(
                company=company,
                created_at__date__gte=start_date,
                created_at__date__lte=end_date,
            )
        )

        daily_map = {}
        for offset in range(days):
            d_obj = start_date + _td(days=offset)
            daily_map[d_obj.isoformat()] = {
                "date": d_obj.isoformat(),
                "label": d_obj.strftime("%d %b"),
                "orders": 0,
                "revenue": 0.0,
                "profit": 0.0,
            }

        cat_labels = dict(RetailProduct.CATEGORY_CHOICES)
        category_map = {}
        top_products_map = {}
        sales_by_source = {
            RetailOrder.SOURCE_POS: {"orders": 0, "revenue": 0.0},
            RetailOrder.SOURCE_WHATSAPP: {"orders": 0, "revenue": 0.0},
            RetailOrder.SOURCE_WEB_AGENT: {"orders": 0, "revenue": 0.0},
            RetailOrder.SOURCE_DASHBOARD: {"orders": 0, "revenue": 0.0},
        }
        payment_methods = {"cash": 0.0, "card": 0.0, "online": 0.0, "cod": 0.0}

        gross_revenue = 0.0
        estimated_cogs = 0.0
        total_collected = 0.0
        pending_dues = 0.0

        for o in orders:
            rev = float(o.total_amount or 0)
            if o.payment_status == RetailOrder.PAY_STATUS_PAID:
                paid = float(o.amount_paid if (o.amount_paid and float(o.amount_paid) > 0) else o.total_amount or 0)
            elif o.payment_status == RetailOrder.PAY_STATUS_PARTIAL:
                paid = float(o.amount_paid or 0)
            else:
                paid = 0.0
            due = max(0.0, rev - paid)

            order_cogs = 0.0
            for oi in o.items.all():
                qty = int(oi.quantity or 0)
                line_rev = float(oi.line_total or 0)
                line_cost = float(oi.cost_price or 0) * qty
                line_profit = line_rev - line_cost
                order_cogs += line_cost

                cat_key = oi.product.category if oi.product else RetailProduct.CAT_OTHER
                c_entry = category_map.setdefault(cat_key, {
                    "category": cat_key,
                    "category_label": cat_labels.get(cat_key, cat_key.title()),
                    "units_sold": 0,
                    "revenue": 0.0,
                    "profit": 0.0,
                })
                c_entry["units_sold"] += qty
                c_entry["revenue"] = round(c_entry["revenue"] + line_rev, 2)
                c_entry["profit"] = round(c_entry["profit"] + line_profit, 2)

                pkey = f"{oi.product_id or oi.item_title}::{oi.variant_label or ''}"
                p_entry = top_products_map.setdefault(pkey, {
                    "product_id": oi.product_id,
                    "variant_id": oi.variant_id,
                    "item_title": oi.item_title,
                    "variant_label": oi.variant_label or "",
                    "units_sold": 0,
                    "revenue": 0.0,
                    "profit": 0.0,
                })
                p_entry["units_sold"] += qty
                p_entry["revenue"] = round(p_entry["revenue"] + line_rev, 2)
                p_entry["profit"] = round(p_entry["profit"] + line_profit, 2)

            order_profit = rev - order_cogs
            gross_revenue += rev
            estimated_cogs += order_cogs
            total_collected += paid
            pending_dues += due

            src_key = o.source if o.source in sales_by_source else RetailOrder.SOURCE_POS
            sales_by_source[src_key]["orders"] += 1
            sales_by_source[src_key]["revenue"] = round(sales_by_source[src_key]["revenue"] + rev, 2)

            if o.payment_method in payment_methods:
                payment_methods[o.payment_method] = round(
                    payment_methods[o.payment_method] + (paid if paid > 0 else rev), 2
                )

            if o.created_at:
                d_iso = timezone.localdate(o.created_at).isoformat()
                if d_iso in daily_map:
                    daily_map[d_iso]["orders"] += 1
                    daily_map[d_iso]["revenue"] = round(daily_map[d_iso]["revenue"] + rev, 2)
                    daily_map[d_iso]["profit"] = round(daily_map[d_iso]["profit"] + order_profit, 2)

        total_orders = len(orders)
        estimated_gross_profit = gross_revenue - estimated_cogs
        average_order_value = round(gross_revenue / total_orders, 2) if total_orders > 0 else 0.0
        total_returns_refunded = round(sum(float(r.refund_amount or 0) for r in returns_qs), 2)

        return Response({
            "period": raw_period,
            "days": days,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
            "financial_summary": {
                "gross_revenue": round(gross_revenue, 2),
                "estimated_cogs": round(estimated_cogs, 2),
                "estimated_gross_profit": round(estimated_gross_profit, 2),
                "total_collected": round(total_collected, 2),
                "pending_dues": round(pending_dues, 2),
                "total_orders": total_orders,
                "average_order_value": average_order_value,
                "total_returns_refunded": total_returns_refunded,
            },
            "daily_trend": [daily_map[k] for k in sorted(daily_map.keys())],
            "category_performance": sorted(
                category_map.values(),
                key=lambda x: (-x["revenue"], -x["units_sold"], x["category"]),
            ),
            "top_selling_products": sorted(
                top_products_map.values(),
                key=lambda x: (-x["revenue"], -x["units_sold"], x["item_title"]),
            )[:10],
            "sales_by_source": sales_by_source,
            "payment_methods": {k: round(v, 2) for k, v in payment_methods.items()},
        }, status=200)
