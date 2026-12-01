"""
Grocery / Supermarket Vertical Part 1 API Views (Strictly Multi-Tenant Isolated via Company).
Supports fractional decimal stock (kg, liter, etc.), perishable expiry enforcement,
atomic POS & delivery order stock deduction/cancellation restore, and Customer 360° accounts.
"""

from datetime import datetime, timedelta
from decimal import Decimal
import re
from typing import Optional

from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from companies.models import Company
from operations.models import (
    GroceryCustomer,
    GroceryOrder,
    GroceryOrderItem,
    GroceryProduct,
)


def _grocery_get_company(request):
    if getattr(request, "user", None) and request.user.is_authenticated:
        return getattr(request.user, "company", None)
    return None


def _grocery_parse_date(val):
    if not val:
        return None
    if hasattr(val, "year"):
        return val
    try:
        return datetime.strptime(str(val).strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _grocery_normalize_phone(phone: str) -> str:
    digits = "".join(ch for ch in str(phone or "") if ch.isdigit())
    return digits[-10:] if len(digits) >= 10 else digits


def _grocery_normalize_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(name or "").strip().lower()).strip()


def _next_grocery_code(company, model_cls, field_name: str, prefix: str, start: int = 1001) -> str:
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


def _serialize_grocery_product(prod: GroceryProduct) -> dict:
    today = timezone.localdate()
    stock = float(prod.stock_qty or 0)
    thresh = float(prod.low_stock_threshold or 0)
    days_until = None
    is_expired = False
    is_expiring_soon = False
    if prod.is_perishable and prod.expiry_date:
        days_until = (prod.expiry_date - today).days
        is_expired = days_until < 0
        is_expiring_soon = days_until <= 7

    return {
        "id": prod.id,
        "sku": prod.sku,
        "name": prod.name,
        "brand": prod.brand or "",
        "category": prod.category,
        "category_label": prod.get_category_display(),
        "unit": prod.unit,
        "cost_price": float(prod.cost_price or 0),
        "selling_price": float(prod.selling_price or 0),
        "stock_qty": stock,
        "low_stock_threshold": thresh,
        "is_low_stock": stock <= thresh,
        "is_out_of_stock": stock <= 0,
        "is_perishable": bool(prod.is_perishable),
        "expiry_date": prod.expiry_date.isoformat() if prod.expiry_date else None,
        "days_until_expiry": days_until,
        "is_expired": is_expired,
        "is_expiring_soon": is_expiring_soon,
        "aisle_location": prod.aisle_location or "",
        "barcode": prod.barcode or "",
        "is_active": bool(prod.is_active),
        "created_at": prod.created_at.isoformat() if prod.created_at else None,
        "updated_at": prod.updated_at.isoformat() if prod.updated_at else None,
    }


def _serialize_grocery_order(order: GroceryOrder) -> dict:
    items = [
        {
            "id": oi.id,
            "product_id": oi.product_id,
            "item_name": oi.item_name,
            "unit": oi.unit,
            "quantity": float(oi.quantity or 0),
            "unit_price": float(oi.unit_price or 0),
            "cost_price": float(oi.cost_price or 0),
            "line_total": float(oi.line_total or 0),
        }
        for oi in order.items.all()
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
        "delivery_slot": order.delivery_slot,
        "delivery_slot_label": order.get_delivery_slot_display(),
        "delivery_address": order.delivery_address or "",
        "subtotal": float(order.subtotal or 0),
        "discount_amount": float(order.discount_amount or 0),
        "delivery_fee": float(order.delivery_fee or 0),
        "total_amount": float(order.total_amount or 0),
        "amount_paid": float(order.amount_paid or 0),
        "balance_due": round(
            0.0 if order.status == GroceryOrder.STATUS_CANCELLED else max(0.0, float(order.total_amount or 0) - float(order.amount_paid or 0)),
            2,
        ),
        "payment_method": order.payment_method,
        "payment_method_label": order.get_payment_method_display(),
        "payment_status": order.payment_status,
        "payment_status_label": order.get_payment_status_display(),
        "status": order.status,
        "status_label": order.get_status_display(),
        "notes": order.notes or "",
        "items": items,
        "items_count": len(items),
        "created_at": order.created_at.isoformat() if order.created_at else None,
        "updated_at": order.updated_at.isoformat() if order.updated_at else None,
    }


def _serialize_grocery_customer(
    cust: GroceryCustomer,
    orders_count: int = 0,
    total_spent: float = 0.0,
    pending_dues: float = 0.0,
    last_order_date: Optional[str] = None,
) -> dict:
    return {
        "id": cust.id,
        "customer_code": cust.customer_code,
        "full_name": cust.full_name,
        "phone": cust.phone,
        "area_sector": cust.area_sector or "",
        "delivery_address": cust.delivery_address or "",
        "loyalty_points": int(cust.loyalty_points or 0),
        "notes": cust.notes or "",
        "orders_count": orders_count,
        "total_spent": round(float(total_spent or 0), 2),
        "pending_dues": round(float(pending_dues or 0), 2),
        "last_order_date": last_order_date,
        "created_at": cust.created_at.isoformat() if cust.created_at else None,
        "updated_at": cust.updated_at.isoformat() if cust.updated_at else None,
    }


class GroceryStockError(ValueError):
    """Structured exception raised when Grocery stock/expiry validation fails."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "insufficient_stock",
        product_id: Optional[int] = None,
        item_name: str = "",
        unit: str = "",
        requested_qty: float = 0.0,
        available_qty: float = 0.0,
    ):
        super().__init__(message)
        self.message = message
        self.code = code
        self.product_id = product_id
        self.item_name = item_name
        self.unit = unit
        self.requested_qty = float(requested_qty or 0)
        self.available_qty = float(available_qty or 0)

    def to_dict(self) -> dict:
        return {
            "detail": self.message,
            "error": self.message,
            "code": self.code,
            "product_id": self.product_id,
            "item_name": self.item_name,
            "unit": self.unit,
            "requested_qty": self.requested_qty,
            "available_qty": self.available_qty,
        }


def find_or_create_grocery_customer(
    *,
    company,
    full_name: str,
    phone: str,
    delivery_address: str = "",
    area_sector: str = "",
) -> Optional[GroceryCustomer]:
    """
    Matches an existing GroceryCustomer ONLY when BOTH normalized phone (`03xx`/`+923xx`)
    AND normalized case-insensitive `full_name` match, generating unique `GCUS-1001`+ codes.
    """
    clean_name = str(full_name or "").strip()[:255]
    clean_phone = str(phone or "").strip()[:50]
    if not company or not clean_phone:
        return None

    norm_phone = _grocery_normalize_phone(clean_phone)
    norm_name = _grocery_normalize_name(clean_name)

    def _find_match():
        for c in GroceryCustomer.objects.filter(company=company).only("id", "full_name", "phone", "delivery_address", "area_sector"):
            phone_ok = (c.phone == clean_phone) or (norm_phone and _grocery_normalize_phone(c.phone) == norm_phone)
            if not phone_ok:
                continue
            if not norm_name or _grocery_normalize_name(c.full_name) == norm_name:
                return GroceryCustomer.objects.get(pk=c.pk)
        return None

    existing = _find_match()
    if existing:
        upd = []
        if delivery_address and not existing.delivery_address:
            existing.delivery_address = str(delivery_address).strip()
            upd.append("delivery_address")
        if area_sector and not existing.area_sector:
            existing.area_sector = str(area_sector).strip()[:120]
            upd.append("area_sector")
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
        code = _next_grocery_code(company, GroceryCustomer, "customer_code", "GCUS", start=1001)
        return GroceryCustomer.objects.create(
            company=company,
            customer_code=code,
            full_name=clean_name,
            phone=clean_phone,
            area_sector=str(area_sector or "").strip()[:120],
            delivery_address=str(delivery_address or "").strip(),
        )


def create_grocery_order_atomic(
    *,
    company,
    items: list,
    customer_name: str,
    customer_phone: str = "",
    customer_id: Optional[int] = None,
    order_type: str = GroceryOrder.TYPE_POS_WALKIN,
    source: str = GroceryOrder.SOURCE_POS,
    delivery_slot: Optional[str] = None,
    delivery_address: str = "",
    discount_amount=0,
    delivery_fee=0,
    payment_method: str = GroceryOrder.PAY_CASH,
    payment_status: Optional[str] = None,
    amount_paid=None,
    status_val: Optional[str] = None,
    notes: str = "",
) -> GroceryOrder:
    """
    Atomically validates fractional decimal stock and perishable expiry dates inside
    `transaction.atomic()` with `select_for_update()`, deducts decimal stock, calculates totals,
    awards loyalty points (`1 pt / Rs. 200` on paid orders), and creates GroceryOrder + items.
    """
    if not items or not isinstance(items, list):
        raise GroceryStockError("Please add at least one grocery item to the order.", code="empty_items")

    clean_cust_name = str(customer_name or "").strip()[:255] or "Walk-in Customer"
    clean_cust_phone = str(customer_phone or "").strip()[:50]

    valid_otype = {c[0] for c in GroceryOrder.ORDER_TYPE_CHOICES}
    otype = order_type if order_type in valid_otype else GroceryOrder.TYPE_POS_WALKIN

    valid_src = {c[0] for c in GroceryOrder.SOURCE_CHOICES}
    src = source if source in valid_src else GroceryOrder.SOURCE_POS

    valid_slots = {c[0] for c in GroceryOrder.DELIVERY_SLOT_CHOICES}
    slot = delivery_slot if delivery_slot in valid_slots else (
        GroceryOrder.SLOT_WALKIN if otype == GroceryOrder.TYPE_POS_WALKIN else GroceryOrder.SLOT_EXPRESS
    )

    valid_pm = {c[0] for c in GroceryOrder.PAYMENT_METHOD_CHOICES}
    pm = payment_method if payment_method in valid_pm else GroceryOrder.PAY_CASH

    default_st = GroceryOrder.STATUS_DELIVERED if otype == GroceryOrder.TYPE_POS_WALKIN else GroceryOrder.STATUS_PENDING
    valid_st = {c[0] for c in GroceryOrder.STATUS_CHOICES}
    st = status_val if status_val in valid_st else default_st

    try:
        discount_dec = max(Decimal("0.00"), Decimal(str(discount_amount or 0)))
    except Exception:
        discount_dec = Decimal("0.00")

    try:
        fee_dec = max(Decimal("0.00"), Decimal(str(delivery_fee or 0)))
    except Exception:
        fee_dec = Decimal("0.00")

    today = timezone.localdate()

    with transaction.atomic():
        Company.objects.select_for_update().get(pk=company.pk)

        subtotal = Decimal("0.00")
        prepared_lines = []

        for raw in items:
            if not isinstance(raw, dict):
                raise GroceryStockError("Invalid line item format.", code="invalid_item")
            prod_id = raw.get("product_id") or raw.get("product")
            try:
                qty = Decimal(str(raw.get("quantity") or 0)).quantize(Decimal("0.001"))
            except Exception:
                qty = Decimal("0.000")
            if qty <= Decimal("0.000"):
                raise GroceryStockError("Quantity must be greater than zero.", code="invalid_quantity")

            prod = GroceryProduct.objects.select_for_update().filter(
                pk=prod_id, company=company, is_active=True
            ).first()
            if not prod:
                raise GroceryStockError("Selected grocery item was not found in this mart.", code="product_not_found")

            if prod.is_perishable and prod.expiry_date and prod.expiry_date < today:
                raise GroceryStockError(
                    f"Cannot sell expired perishable item: {prod.name} (expired on {prod.expiry_date.isoformat()}).",
                    code="expired_product",
                    product_id=prod.id,
                    item_name=prod.name,
                    unit=prod.unit,
                )

            avail = Decimal(prod.stock_qty or 0).quantize(Decimal("0.001"))
            if avail < qty:
                raise GroceryStockError(
                    f"Insufficient stock for {prod.name}: requested {float(qty)} {prod.unit}, only {float(avail)} {prod.unit} available.",
                    code="insufficient_stock",
                    product_id=prod.id,
                    item_name=prod.name,
                    unit=prod.unit,
                    requested_qty=float(qty),
                    available_qty=float(avail),
                )

            prod.stock_qty = (avail - qty).quantize(Decimal("0.001"))
            prod.save(update_fields=["stock_qty", "updated_at"])

            unit_price = prod.selling_price
            if raw.get("unit_price") not in (None, ""):
                try:
                    unit_price = max(Decimal("0.00"), Decimal(str(raw["unit_price"])))
                except Exception:
                    pass

            line_total = (qty * Decimal(unit_price)).quantize(Decimal("0.01"))
            subtotal += line_total
            prepared_lines.append({
                "product": prod,
                "item_name": prod.name,
                "unit": prod.unit,
                "quantity": qty,
                "unit_price": unit_price,
                "cost_price": prod.cost_price or Decimal("0.00"),
                "line_total": line_total,
            })

        discount_capped = min(discount_dec, subtotal)
        total_amount = max(Decimal("0.00"), (subtotal - discount_capped + fee_dec).quantize(Decimal("0.01")))

        valid_pstat = {c[0] for c in GroceryOrder.PAYMENT_STATUS_CHOICES}
        if payment_status in valid_pstat:
            pstat = payment_status
        elif pm in (GroceryOrder.PAY_COD, GroceryOrder.PAY_CREDIT):
            pstat = GroceryOrder.PAY_STATUS_UNPAID
        elif otype == GroceryOrder.TYPE_POS_WALKIN:
            pstat = GroceryOrder.PAY_STATUS_PAID
        else:
            pstat = GroceryOrder.PAY_STATUS_UNPAID

        if amount_paid not in (None, ""):
            try:
                paid_dec = max(Decimal("0.00"), min(total_amount, Decimal(str(amount_paid))))
            except Exception:
                paid_dec = total_amount if pstat == GroceryOrder.PAY_STATUS_PAID else Decimal("0.00")
        else:
            paid_dec = total_amount if pstat == GroceryOrder.PAY_STATUS_PAID else Decimal("0.00")

        linked_customer = None
        if customer_id:
            linked_customer = GroceryCustomer.objects.select_for_update().filter(pk=customer_id, company=company).first()
        if linked_customer is None and clean_cust_phone:
            linked_customer = find_or_create_grocery_customer(
                company=company,
                full_name=clean_cust_name,
                phone=clean_cust_phone,
                delivery_address=delivery_address,
            )

        if linked_customer is not None and pstat == GroceryOrder.PAY_STATUS_PAID:
            pts = int(total_amount // Decimal("200"))
            if pts > 0:
                linked_customer.loyalty_points = int(linked_customer.loyalty_points or 0) + pts
                linked_customer.save(update_fields=["loyalty_points", "updated_at"])

        order_num = _next_grocery_code(company, GroceryOrder, "order_number", "ORD-G", start=1001)
        order = GroceryOrder.objects.create(
            company=company,
            order_number=order_num,
            customer=linked_customer,
            customer_name=linked_customer.full_name if (linked_customer and clean_cust_name == "Walk-in Customer") else clean_cust_name,
            customer_phone=clean_cust_phone or (linked_customer.phone if linked_customer else ""),
            order_type=otype,
            source=src,
            delivery_slot=slot,
            delivery_address=str(delivery_address or "").strip(),
            subtotal=subtotal.quantize(Decimal("0.01")),
            discount_amount=discount_capped.quantize(Decimal("0.01")),
            delivery_fee=fee_dec.quantize(Decimal("0.01")),
            total_amount=total_amount,
            amount_paid=paid_dec.quantize(Decimal("0.01")),
            payment_method=pm,
            payment_status=pstat,
            status=st,
            notes=str(notes or "").strip(),
        )
        for ln in prepared_lines:
            GroceryOrderItem.objects.create(order=order, **ln)

    return GroceryOrder.objects.select_related("customer").prefetch_related("items").get(pk=order.pk)


def restore_grocery_order_stock_atomic(company, order: GroceryOrder):
    """Restores exact fractional decimal stock quantities when a GroceryOrder is cancelled/deleted."""
    with transaction.atomic():
        Company.objects.select_for_update().get(pk=company.pk)
        for oi in order.items.all():
            if oi.product_id:
                prod = GroceryProduct.objects.select_for_update().filter(pk=oi.product_id, company=company).first()
                if prod:
                    prod.stock_qty = (Decimal(prod.stock_qty or 0) + Decimal(oi.quantity or 0)).quantize(Decimal("0.001"))
                    prod.save(update_fields=["stock_qty", "updated_at"])


class GroceryProductListCreateAPIView(APIView):
    """GET / POST /api/operations/grocery/products/"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        company = _grocery_get_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)

        products = list(
            GroceryProduct.objects.filter(company=company, is_active=True).order_by("name", "id")
        )
        serialized_all = [_serialize_grocery_product(p) for p in products]

        low_stock_count = sum(1 for p in serialized_all if p["is_low_stock"])
        expiring_soon_count = sum(1 for p in serialized_all if p["is_expiring_soon"])
        expired_count = sum(1 for p in serialized_all if p["is_expired"])
        inventory_value = round(
            sum(float(p["selling_price"]) * float(p["stock_qty"]) for p in serialized_all), 2
        )

        cat = str(request.query_params.get("category") or "").strip().lower()
        low_only = str(request.query_params.get("low_stock") or "").strip().lower() in ("1", "true", "yes")
        exp_only = str(request.query_params.get("expiring_soon") or "").strip().lower() in ("1", "true", "yes")
        perish_only = str(request.query_params.get("perishable") or "").strip().lower() in ("1", "true", "yes")
        search = str(request.query_params.get("search") or "").strip().lower()

        filtered = serialized_all
        if cat and cat != "all":
            filtered = [p for p in filtered if p["category"] == cat]
        if low_only:
            filtered = [p for p in filtered if p["is_low_stock"]]
        if exp_only:
            filtered = [p for p in filtered if p["is_expiring_soon"]]
        if perish_only:
            filtered = [p for p in filtered if p["is_perishable"]]
        if search:
            filtered = [
                p for p in filtered
                if search in p["name"].lower()
                or search in p["sku"].lower()
                or search in p["brand"].lower()
                or search in p["barcode"].lower()
                or search in p["aisle_location"].lower()
            ]

        return Response({
            "count": len(filtered),
            "summary": {
                "total_items": len(serialized_all),
                "low_stock_count": low_stock_count,
                "expiring_soon_count": expiring_soon_count,
                "expired_count": expired_count,
                "inventory_value": inventory_value,
            },
            "results": filtered,
        }, status=200)

    def post(self, request):
        company = _grocery_get_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)

        name = str(request.data.get("name") or "").strip()
        if not name:
            return Response({"name": "Item name is required."}, status=400)

        cat = str(request.data.get("category") or GroceryProduct.CAT_OTHER).strip().lower()
        if cat not in {c[0] for c in GroceryProduct.CATEGORY_CHOICES}:
            cat = GroceryProduct.CAT_OTHER

        unit = str(request.data.get("unit") or GroceryProduct.UNIT_PIECE).strip().lower()
        if unit not in {c[0] for c in GroceryProduct.UNIT_CHOICES}:
            unit = GroceryProduct.UNIT_PIECE

        try:
            with transaction.atomic():
                Company.objects.select_for_update().get(pk=company.pk)
                raw_sku = str(request.data.get("sku") or "").strip()[:60]
                sku = raw_sku or _next_grocery_code(company, GroceryProduct, "sku", "GRC", start=1001)
                if GroceryProduct.objects.filter(company=company, sku=sku).exists():
                    return Response({"sku": f"SKU '{sku}' already exists in this mart."}, status=400)

                prod = GroceryProduct.objects.create(
                    company=company,
                    sku=sku,
                    name=name[:255],
                    brand=str(request.data.get("brand") or "").strip()[:120],
                    category=cat,
                    unit=unit,
                    cost_price=Decimal(str(request.data.get("cost_price") or 0)),
                    selling_price=Decimal(str(request.data.get("selling_price") or 0)),
                    stock_qty=max(Decimal("0.000"), Decimal(str(request.data.get("stock_qty") or 0)).quantize(Decimal("0.001"))),
                    low_stock_threshold=max(Decimal("0.000"), Decimal(str(request.data.get("low_stock_threshold") or 5)).quantize(Decimal("0.001"))),
                    is_perishable=bool(request.data.get("is_perishable", False)),
                    expiry_date=_grocery_parse_date(request.data.get("expiry_date")),
                    aisle_location=str(request.data.get("aisle_location") or "").strip()[:120],
                    barcode=str(request.data.get("barcode") or "").strip()[:80],
                    is_active=True,
                )
        except Exception as exc:
            return Response({"detail": str(exc)}, status=400)

        return Response(_serialize_grocery_product(prod), status=201)


class GroceryProductDetailAPIView(APIView):
    """GET / PATCH / DELETE /api/operations/grocery/products/<pk>/"""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk: int):
        company = _grocery_get_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)
        prod = get_object_or_404(GroceryProduct, pk=pk, company=company)
        return Response(_serialize_grocery_product(prod), status=200)

    def patch(self, request, pk: int):
        company = _grocery_get_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)

        with transaction.atomic():
            prod = get_object_or_404(GroceryProduct.objects.select_for_update(), pk=pk, company=company)

            if "stock_delta" in request.data and request.data.get("stock_delta") not in (None, ""):
                try:
                    delta = Decimal(str(request.data.get("stock_delta")))
                except Exception:
                    return Response({"stock_delta": "Invalid stock delta."}, status=400)
                prod.stock_qty = max(
                    Decimal("0.000"),
                    (Decimal(prod.stock_qty or 0) + delta).quantize(Decimal("0.001")),
                )
                prod.save(update_fields=["stock_qty", "updated_at"])
                return Response(_serialize_grocery_product(prod), status=200)

            for field in ("name", "brand", "aisle_location", "barcode"):
                if field in request.data:
                    setattr(prod, field, str(request.data[field] or "").strip())
            if "sku" in request.data and str(request.data["sku"]).strip():
                new_sku = str(request.data["sku"]).strip()[:60]
                if new_sku != prod.sku and GroceryProduct.objects.filter(company=company, sku=new_sku).exists():
                    return Response({"sku": f"SKU '{new_sku}' already exists."}, status=400)
                prod.sku = new_sku
            if "category" in request.data:
                cat = str(request.data["category"] or "").strip().lower()
                if cat in {c[0] for c in GroceryProduct.CATEGORY_CHOICES}:
                    prod.category = cat
            if "unit" in request.data:
                unit = str(request.data["unit"] or "").strip().lower()
                if unit in {c[0] for c in GroceryProduct.UNIT_CHOICES}:
                    prod.unit = unit
            for dec_field in ("cost_price", "selling_price"):
                if dec_field in request.data and request.data[dec_field] not in (None, ""):
                    setattr(prod, dec_field, Decimal(str(request.data[dec_field])))
            if "stock_qty" in request.data and request.data["stock_qty"] not in (None, ""):
                prod.stock_qty = max(Decimal("0.000"), Decimal(str(request.data["stock_qty"])).quantize(Decimal("0.001")))
            if "low_stock_threshold" in request.data and request.data["low_stock_threshold"] not in (None, ""):
                prod.low_stock_threshold = max(Decimal("0.000"), Decimal(str(request.data["low_stock_threshold"])).quantize(Decimal("0.001")))
            if "is_perishable" in request.data:
                prod.is_perishable = bool(request.data["is_perishable"])
            if "expiry_date" in request.data:
                prod.expiry_date = _grocery_parse_date(request.data.get("expiry_date"))
            if "is_active" in request.data:
                prod.is_active = bool(request.data["is_active"])
            prod.save()

        return Response(_serialize_grocery_product(prod), status=200)

    def delete(self, request, pk: int):
        company = _grocery_get_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)
        prod = get_object_or_404(GroceryProduct, pk=pk, company=company)
        prod.is_active = False
        prod.save(update_fields=["is_active", "updated_at"])
        return Response(status=204)


class GroceryOrderListCreateAPIView(APIView):
    """GET / POST /api/operations/grocery/orders/"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        company = _grocery_get_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)

        all_orders = list(
            GroceryOrder.objects.filter(company=company)
            .select_related("customer")
            .prefetch_related("items")
            .order_by("-created_at", "-id")
        )
        today = timezone.localdate()
        today_orders = [o for o in all_orders if o.created_at and timezone.localdate(o.created_at) == today]

        summary = {
            "total_orders": len(all_orders),
            "today_orders": len([o for o in today_orders if o.status != GroceryOrder.STATUS_CANCELLED]),
            "today_revenue": round(
                sum(float(o.total_amount or 0) for o in today_orders if o.status != GroceryOrder.STATUS_CANCELLED), 2
            ),
            "pending_count": sum(1 for o in all_orders if o.status == GroceryOrder.STATUS_PENDING),
            "packing_count": sum(1 for o in all_orders if o.status in (GroceryOrder.STATUS_CONFIRMED, GroceryOrder.STATUS_PACKING)),
            "out_for_delivery_count": sum(1 for o in all_orders if o.status == GroceryOrder.STATUS_OUT_FOR_DELIVERY),
            "delivered_count": sum(1 for o in all_orders if o.status == GroceryOrder.STATUS_DELIVERED),
        }

        st_f = str(request.query_params.get("status") or "").strip().lower()
        slot_f = str(request.query_params.get("delivery_slot") or "").strip().lower()
        src_f = str(request.query_params.get("source") or "").strip().lower()
        dt_f = _grocery_parse_date(request.query_params.get("date"))
        search = str(request.query_params.get("search") or "").strip().lower()

        filtered = all_orders
        if st_f and st_f != "all":
            filtered = [o for o in filtered if o.status == st_f]
        if slot_f and slot_f != "all":
            filtered = [o for o in filtered if o.delivery_slot == slot_f]
        if src_f and src_f != "all":
            filtered = [o for o in filtered if o.source == src_f]
        if dt_f:
            filtered = [o for o in filtered if o.created_at and timezone.localdate(o.created_at) == dt_f]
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
            "results": [_serialize_grocery_order(o) for o in filtered[:250]],
        }, status=200)

    def post(self, request):
        company = _grocery_get_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)

        try:
            order = create_grocery_order_atomic(
                company=company,
                items=request.data.get("items") or [],
                customer_name=request.data.get("customer_name") or "Walk-in Customer",
                customer_phone=request.data.get("customer_phone") or "",
                customer_id=request.data.get("customer_id"),
                order_type=str(request.data.get("order_type") or GroceryOrder.TYPE_POS_WALKIN).strip().lower(),
                source=str(request.data.get("source") or GroceryOrder.SOURCE_POS).strip().lower(),
                delivery_slot=request.data.get("delivery_slot"),
                delivery_address=request.data.get("delivery_address") or "",
                discount_amount=request.data.get("discount_amount") or 0,
                delivery_fee=request.data.get("delivery_fee") or 0,
                payment_method=str(request.data.get("payment_method") or GroceryOrder.PAY_CASH).strip().lower(),
                payment_status=request.data.get("payment_status"),
                amount_paid=request.data.get("amount_paid"),
                status_val=request.data.get("status"),
                notes=request.data.get("notes") or "",
            )
        except GroceryStockError as se:
            return Response(se.to_dict(), status=400)

        return Response(_serialize_grocery_order(order), status=201)


class GroceryOrderDetailAPIView(APIView):
    """GET / PATCH / DELETE /api/operations/grocery/orders/<pk>/"""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk: int):
        company = _grocery_get_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)
        order = get_object_or_404(
            GroceryOrder.objects.select_related("customer").prefetch_related("items"),
            pk=pk,
            company=company,
        )
        return Response(_serialize_grocery_order(order), status=200)

    def patch(self, request, pk: int):
        company = _grocery_get_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)

        with transaction.atomic():
            order = get_object_or_404(GroceryOrder.objects.select_for_update(), pk=pk, company=company)
            old_status = order.status
            old_pay_status = order.payment_status

            if "status" in request.data:
                new_status = str(request.data["status"] or "").strip().lower()
                if new_status not in {c[0] for c in GroceryOrder.STATUS_CHOICES}:
                    return Response({"status": "Invalid order status."}, status=400)
                if new_status == GroceryOrder.STATUS_CANCELLED and old_status != GroceryOrder.STATUS_CANCELLED:
                    restore_grocery_order_stock_atomic(company, order)
                order.status = new_status

            if "payment_status" in request.data:
                ps = str(request.data["payment_status"] or "").strip().lower()
                if ps in {c[0] for c in GroceryOrder.PAYMENT_STATUS_CHOICES}:
                    order.payment_status = ps
                    if ps == GroceryOrder.PAY_STATUS_PAID:
                        order.amount_paid = order.total_amount
                        if old_pay_status != GroceryOrder.PAY_STATUS_PAID and order.customer_id:
                            cust = GroceryCustomer.objects.select_for_update().filter(pk=order.customer_id, company=company).first()
                            if cust:
                                pts = int(Decimal(order.total_amount or 0) // Decimal("200"))
                                if pts > 0:
                                    cust.loyalty_points = int(cust.loyalty_points or 0) + pts
                                    cust.save(update_fields=["loyalty_points", "updated_at"])

            if "payment_method" in request.data:
                pm = str(request.data["payment_method"] or "").strip().lower()
                if pm in {c[0] for c in GroceryOrder.PAYMENT_METHOD_CHOICES}:
                    order.payment_method = pm
            if "delivery_slot" in request.data:
                sl = str(request.data["delivery_slot"] or "").strip().lower()
                if sl in {c[0] for c in GroceryOrder.DELIVERY_SLOT_CHOICES}:
                    order.delivery_slot = sl
            if "delivery_address" in request.data:
                order.delivery_address = str(request.data["delivery_address"] or "").strip()
            if "notes" in request.data:
                order.notes = str(request.data["notes"] or "").strip()
            order.save()

        order = GroceryOrder.objects.select_related("customer").prefetch_related("items").get(pk=order.pk)
        return Response(_serialize_grocery_order(order), status=200)

    def delete(self, request, pk: int):
        company = _grocery_get_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)
        with transaction.atomic():
            order = get_object_or_404(GroceryOrder.objects.select_for_update(), pk=pk, company=company)
            if order.status != GroceryOrder.STATUS_CANCELLED:
                restore_grocery_order_stock_atomic(company, order)
            order.delete()
        return Response(status=204)


class GroceryCustomerListCreateAPIView(APIView):
    """GET / POST /api/operations/grocery/customers/"""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        company = _grocery_get_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)

        customers = list(GroceryCustomer.objects.filter(company=company).order_by("-created_at", "-id"))
        orders = list(
            GroceryOrder.objects.filter(company=company, customer__isnull=False)
            .exclude(status=GroceryOrder.STATUS_CANCELLED)
            .order_by("-created_at")
        )
        stats = {}
        for o in orders:
            s = stats.setdefault(o.customer_id, {
                "orders_count": 0,
                "total_spent": 0.0,
                "pending_dues": 0.0,
                "last_order_date": None,
            })
            s["orders_count"] += 1
            tot = float(o.total_amount or 0)
            paid = float(o.amount_paid if (o.payment_status == GroceryOrder.PAY_STATUS_PAID and (o.amount_paid or 0) > 0) else (o.total_amount if o.payment_status == GroceryOrder.PAY_STATUS_PAID else (o.amount_paid or 0)))
            s["total_spent"] += tot
            s["pending_dues"] += max(0.0, tot - paid)
            if s["last_order_date"] is None and o.created_at:
                s["last_order_date"] = timezone.localdate(o.created_at).isoformat()

        results_all = [
            _serialize_grocery_customer(
                c,
                orders_count=stats.get(c.id, {}).get("orders_count", 0),
                total_spent=stats.get(c.id, {}).get("total_spent", 0.0),
                pending_dues=stats.get(c.id, {}).get("pending_dues", 0.0),
                last_order_date=stats.get(c.id, {}).get("last_order_date"),
            )
            for c in customers
        ]

        summary = {
            "total_customers": len(results_all),
            "total_pending_dues": round(sum(r["pending_dues"] for r in results_all), 2),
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
                or search in r["area_sector"].lower()
            ]

        return Response({
            "count": len(filtered),
            "summary": summary,
            "results": filtered[:250],
        }, status=200)

    def post(self, request):
        company = _grocery_get_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)

        full_name = str(request.data.get("full_name") or "").strip()
        phone = str(request.data.get("phone") or "").strip()
        if not full_name:
            return Response({"full_name": "Customer full name is required."}, status=400)
        if not phone:
            return Response({"phone": "Phone number is required."}, status=400)

        cust = find_or_create_grocery_customer(
            company=company,
            full_name=full_name,
            phone=phone,
            delivery_address=str(request.data.get("delivery_address") or "").strip(),
            area_sector=str(request.data.get("area_sector") or "").strip(),
        )
        if request.data.get("notes"):
            cust.notes = str(request.data["notes"]).strip()
            cust.save(update_fields=["notes", "updated_at"])
        return Response(_serialize_grocery_customer(cust), status=201)


class GroceryCustomerDetailAPIView(APIView):
    """GET (Customer 360°) / PATCH / DELETE /api/operations/grocery/customers/<pk>/"""
    permission_classes = [IsAuthenticated]

    def get(self, request, pk: int):
        company = _grocery_get_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)
        cust = get_object_or_404(GroceryCustomer, pk=pk, company=company)
        orders = list(
            GroceryOrder.objects.filter(company=company, customer=cust)
            .select_related("customer")
            .prefetch_related("items")
            .order_by("-created_at", "-id")
        )
        non_cancelled = [o for o in orders if o.status != GroceryOrder.STATUS_CANCELLED]
        total_spent = sum(float(o.total_amount or 0) for o in non_cancelled)
        pending_dues = sum(
            max(0.0, float(o.total_amount or 0) - float(o.amount_paid or 0))
            for o in non_cancelled
        )
        last_dt = timezone.localdate(orders[0].created_at).isoformat() if orders and orders[0].created_at else None

        payload = _serialize_grocery_customer(
            cust,
            orders_count=len(non_cancelled),
            total_spent=total_spent,
            pending_dues=pending_dues,
            last_order_date=last_dt,
        )
        payload["orders"] = [_serialize_grocery_order(o) for o in orders]
        return Response(payload, status=200)

    def patch(self, request, pk: int):
        company = _grocery_get_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)
        cust = get_object_or_404(GroceryCustomer, pk=pk, company=company)
        for f in ("full_name", "phone", "area_sector", "delivery_address", "notes"):
            if f in request.data:
                setattr(cust, f, str(request.data[f] or "").strip())
        if "loyalty_points" in request.data and request.data["loyalty_points"] not in (None, ""):
            cust.loyalty_points = max(0, int(request.data["loyalty_points"]))
        cust.save()
        return Response(_serialize_grocery_customer(cust), status=200)

    def delete(self, request, pk: int):
        company = _grocery_get_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)
        cust = get_object_or_404(GroceryCustomer, pk=pk, company=company)
        cust.delete()
        return Response(status=204)


class GroceryDashboardLedgerAPIView(APIView):
    """
    GET /api/operations/grocery/dashboard-ledger/?date=YYYY-MM-DD
    Bird's-Eye Daily Mart Ledger, Delivery Slot Queue, Urgent Shelf Alerts & Cash/Khata Register.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        company = _grocery_get_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)

        today = timezone.localdate()
        target_date = _grocery_parse_date(request.query_params.get("date")) or today

        orders = list(
            GroceryOrder.objects.filter(company=company, created_at__date=target_date)
            .select_related("customer")
            .prefetch_related("items")
            .order_by("created_at", "id")
        )
        new_customers_today = GroceryCustomer.objects.filter(
            company=company, created_at__date=target_date
        ).count()

        products = list(
            GroceryProduct.objects.filter(company=company, is_active=True).order_by("name", "id")
        )
        low_stock_candidates = []
        expiring_candidates = []
        low_stock_items_count = 0
        expiring_soon_count = 0

        for p in products:
            qty = float(p.stock_qty or 0)
            thresh = float(p.low_stock_threshold or 0)
            if qty <= thresh:
                low_stock_items_count += 1
                low_stock_candidates.append({
                    "product_id": p.id,
                    "sku": p.sku,
                    "name": p.name,
                    "stock_qty": qty,
                    "low_stock_threshold": thresh,
                    "unit": p.unit,
                })
            if p.is_perishable and p.expiry_date:
                days_left = (p.expiry_date - today).days
                if days_left <= 7:
                    expiring_soon_count += 1
                    expiring_candidates.append({
                        "product_id": p.id,
                        "sku": p.sku,
                        "name": p.name,
                        "expiry_date": p.expiry_date.isoformat(),
                        "days_until_expiry": days_left,
                        "stock_qty": qty,
                        "unit": p.unit,
                    })

        low_stock_candidates.sort(key=lambda x: (x["stock_qty"], x["name"], x["sku"]))
        expiring_candidates.sort(key=lambda x: (x["days_until_expiry"], x["name"]))

        orders_today = 0
        pending_packing_count = 0
        out_for_delivery_count = 0
        delivered_today_count = 0
        cancelled_today_count = 0
        gross_sales_today = 0.0
        collected_today = 0.0
        pending_khata_or_cod = 0.0
        collection_by_method = {"cash": 0.0, "card": 0.0, "online": 0.0, "cod": 0.0, "credit": 0.0}
        delivery_slot_queue = {"express": 0, "morning": 0, "afternoon": 0, "evening": 0, "walkin": 0}

        daily_ledger = []
        total_billed = 0.0
        total_collected = 0.0
        total_balance_due = 0.0

        for o in orders:
            is_cancelled = o.status == GroceryOrder.STATUS_CANCELLED
            if is_cancelled:
                cancelled_today_count += 1
            else:
                orders_today += 1
                slot_key = o.delivery_slot if o.delivery_slot in delivery_slot_queue else "walkin"
                delivery_slot_queue[slot_key] += 1

            if o.status in (GroceryOrder.STATUS_PENDING, GroceryOrder.STATUS_CONFIRMED, GroceryOrder.STATUS_PACKING):
                pending_packing_count += 1
            elif o.status == GroceryOrder.STATUS_OUT_FOR_DELIVERY:
                out_for_delivery_count += 1
            elif o.status == GroceryOrder.STATUS_DELIVERED:
                delivered_today_count += 1

            billed = 0.0 if is_cancelled else float(o.total_amount or 0)
            if is_cancelled or o.payment_status == GroceryOrder.PAY_STATUS_REFUNDED:
                paid = 0.0
            elif o.payment_status == GroceryOrder.PAY_STATUS_PAID:
                paid = float(o.amount_paid if (o.amount_paid and float(o.amount_paid) > 0) else o.total_amount or 0)
            elif o.payment_status == GroceryOrder.PAY_STATUS_PARTIAL:
                paid = float(o.amount_paid or 0)
            else:
                paid = 0.0

            due = 0.0 if is_cancelled else max(0.0, billed - paid)

            if not is_cancelled:
                gross_sales_today += billed
                collected_today += paid
                pending_khata_or_cod += due
                if paid > 0 and o.payment_method in collection_by_method:
                    collection_by_method[o.payment_method] = round(
                        collection_by_method[o.payment_method] + paid, 2
                    )

            total_billed += billed
            total_collected += paid
            total_balance_due += due

            local_dt = timezone.localtime(o.created_at) if o.created_at else None
            items_summary = ", ".join(
                f"{float(oi.quantity):g} {oi.unit} {oi.item_name}"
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
                "delivery_slot": o.delivery_slot,
                "delivery_slot_label": o.get_delivery_slot_display(),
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

        return Response({
            "date": target_date.isoformat(),
            "today_summary": {
                "orders_today": orders_today,
                "pending_packing_count": pending_packing_count,
                "out_for_delivery_count": out_for_delivery_count,
                "delivered_today_count": delivered_today_count,
                "cancelled_today_count": cancelled_today_count,
                "gross_sales_today": round(gross_sales_today, 2),
                "collected_today": round(collected_today, 2),
                "pending_khata_or_cod": round(pending_khata_or_cod, 2),
                "collection_by_method": {k: round(v, 2) for k, v in collection_by_method.items()},
                "low_stock_items_count": low_stock_items_count,
                "expiring_soon_count": expiring_soon_count,
                "new_customers_today": new_customers_today,
            },
            "delivery_slot_queue": delivery_slot_queue,
            "urgent_alerts": {
                "low_stock_alerts": low_stock_candidates[:5],
                "expiring_soon_alerts": expiring_candidates[:5],
            },
            "daily_ledger": daily_ledger,
            "ledger_totals": {
                "total_rows": len(daily_ledger),
                "total_billed": round(total_billed, 2),
                "total_collected": round(total_collected, 2),
                "total_balance_due": round(total_balance_due, 2),
            },
        }, status=200)


class GroceryReportsAPIView(APIView):
    """
    GET /api/operations/grocery/reports/?period=7d|30d|90d
    Dedicated Historical Financial, Perishable Expiry Risk & Delivery Slot Analytics.
    """
    permission_classes = [IsAuthenticated]

    def get(self, request):
        company = _grocery_get_company(request)
        if not company:
            return Response({"detail": "User has no associated company."}, status=403)

        raw_period = str(request.query_params.get("period") or "30d").strip().lower()
        period_map = {"7d": 7, "30d": 30, "90d": 90}
        if raw_period not in period_map:
            raw_period = "30d"
        days = period_map[raw_period]

        end_date = timezone.localdate()
        start_date = end_date - timedelta(days=days - 1)

        orders = list(
            GroceryOrder.objects.filter(
                company=company,
                created_at__date__gte=start_date,
                created_at__date__lte=end_date,
            )
            .exclude(status=GroceryOrder.STATUS_CANCELLED)
            .prefetch_related("items", "items__product")
            .order_by("created_at", "id")
        )

        # Expiry Risk Report across active perishables expiring within 7 days
        risk_cutoff = end_date + timedelta(days=7)
        perishables_at_risk = list(
            GroceryProduct.objects.filter(
                company=company,
                is_active=True,
                is_perishable=True,
                expiry_date__isnull=False,
                expiry_date__lte=risk_cutoff,
            ).order_by("expiry_date", "name")
        )
        expiry_risk_report = []
        expiry_risk_value = 0.0
        for p in perishables_at_risk:
            qty = float(p.stock_qty or 0)
            price = float(p.selling_price or 0)
            val = round(qty * price, 2)
            expiry_risk_value += val
            expiry_risk_report.append({
                "product_id": p.id,
                "sku": p.sku,
                "name": p.name,
                "expiry_date": p.expiry_date.isoformat(),
                "days_until_expiry": (p.expiry_date - end_date).days,
                "stock_qty": qty,
                "unit": p.unit,
                "selling_price": price,
                "retail_value_at_risk": val,
            })

        daily_map = {}
        for offset in range(days):
            d_obj = start_date + timedelta(days=offset)
            daily_map[d_obj.isoformat()] = {
                "date": d_obj.isoformat(),
                "label": d_obj.strftime("%d %b"),
                "orders": 0,
                "revenue": 0.0,
                "profit": 0.0,
            }

        cat_labels = dict(GroceryProduct.CATEGORY_CHOICES)
        category_map = {}
        top_items_map = {}
        sales_by_source = {
            GroceryOrder.SOURCE_POS: {"orders": 0, "revenue": 0.0},
            GroceryOrder.SOURCE_WHATSAPP: {"orders": 0, "revenue": 0.0},
            GroceryOrder.SOURCE_WEB_AGENT: {"orders": 0, "revenue": 0.0},
            GroceryOrder.SOURCE_DASHBOARD: {"orders": 0, "revenue": 0.0},
        }
        delivery_slot_breakdown = {
            GroceryOrder.SLOT_EXPRESS: {"orders": 0, "revenue": 0.0},
            GroceryOrder.SLOT_MORNING: {"orders": 0, "revenue": 0.0},
            GroceryOrder.SLOT_AFTERNOON: {"orders": 0, "revenue": 0.0},
            GroceryOrder.SLOT_EVENING: {"orders": 0, "revenue": 0.0},
            GroceryOrder.SLOT_WALKIN: {"orders": 0, "revenue": 0.0},
        }
        payment_methods = {"cash": 0.0, "card": 0.0, "online": 0.0, "cod": 0.0, "credit": 0.0}

        gross_revenue = 0.0
        estimated_cogs = 0.0
        total_collected = 0.0
        pending_khata_dues = 0.0

        for o in orders:
            rev = float(o.total_amount or 0)
            if o.payment_status == GroceryOrder.PAY_STATUS_PAID:
                paid = float(o.amount_paid if (o.amount_paid and float(o.amount_paid) > 0) else o.total_amount or 0)
            elif o.payment_status == GroceryOrder.PAY_STATUS_PARTIAL:
                paid = float(o.amount_paid or 0)
            else:
                paid = 0.0
            due = max(0.0, rev - paid)

            order_cogs = 0.0
            for oi in o.items.all():
                qty = float(oi.quantity or 0)
                line_rev = float(oi.line_total or 0)
                line_cost = float(oi.cost_price or 0) * qty
                line_profit = line_rev - line_cost
                order_cogs += line_cost

                cat_key = oi.product.category if oi.product else GroceryProduct.CAT_OTHER
                c_entry = category_map.setdefault(cat_key, {
                    "category": cat_key,
                    "category_label": cat_labels.get(cat_key, cat_key.title()),
                    "units_sold": 0.0,
                    "revenue": 0.0,
                    "profit": 0.0,
                })
                c_entry["units_sold"] = round(c_entry["units_sold"] + qty, 3)
                c_entry["revenue"] = round(c_entry["revenue"] + line_rev, 2)
                c_entry["profit"] = round(c_entry["profit"] + line_profit, 2)

                pkey = f"{oi.product_id or oi.item_name}::{oi.unit}"
                p_entry = top_items_map.setdefault(pkey, {
                    "product_id": oi.product_id,
                    "item_name": oi.item_name,
                    "unit": oi.unit,
                    "quantity_sold": 0.0,
                    "revenue": 0.0,
                    "profit": 0.0,
                })
                p_entry["quantity_sold"] = round(p_entry["quantity_sold"] + qty, 3)
                p_entry["revenue"] = round(p_entry["revenue"] + line_rev, 2)
                p_entry["profit"] = round(p_entry["profit"] + line_profit, 2)

            order_profit = rev - order_cogs
            gross_revenue += rev
            estimated_cogs += order_cogs
            total_collected += paid
            pending_khata_dues += due

            src_key = o.source if o.source in sales_by_source else GroceryOrder.SOURCE_POS
            sales_by_source[src_key]["orders"] += 1
            sales_by_source[src_key]["revenue"] = round(sales_by_source[src_key]["revenue"] + rev, 2)

            slot_key = o.delivery_slot if o.delivery_slot in delivery_slot_breakdown else GroceryOrder.SLOT_WALKIN
            delivery_slot_breakdown[slot_key]["orders"] += 1
            delivery_slot_breakdown[slot_key]["revenue"] = round(delivery_slot_breakdown[slot_key]["revenue"] + rev, 2)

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
        average_basket_value = round(gross_revenue / total_orders, 2) if total_orders > 0 else 0.0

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
                "pending_khata_dues": round(pending_khata_dues, 2),
                "total_orders": total_orders,
                "average_basket_value": average_basket_value,
                "expiry_risk_value": round(expiry_risk_value, 2),
            },
            "daily_trend": [daily_map[k] for k in sorted(daily_map.keys())],
            "category_performance": sorted(
                category_map.values(),
                key=lambda x: (-x["revenue"], -x["units_sold"], x["category"]),
            ),
            "top_selling_items": sorted(
                top_items_map.values(),
                key=lambda x: (-x["revenue"], -x["quantity_sold"], x["item_name"]),
            )[:10],
            "sales_by_source": sales_by_source,
            "delivery_slot_breakdown": delivery_slot_breakdown,
            "payment_methods": {k: round(v, 2) for k, v in payment_methods.items()},
            "expiry_risk_report": expiry_risk_report,
        }, status=200)
