"""
Pharmacy Vertical DRF Views (Strictly Multi-Tenant Isolated).
Module 1: Medicine Inventory, Stock Batches, Expiry Alerts & Inventory KPIs.
"""

from datetime import datetime, timedelta
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Count, Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from companies.models import Company
from operations.models import (
    PharmacyBatch,
    PharmacyCustomer,
    PharmacyMedicine,
    PharmacyOrder,
    PharmacyOrderItem,
    PharmacyPrescriptionUpload,
    PharmacyRefillReminder,
)


def _parse_date(val):
    if not val:
        return None
    if hasattr(val, "year"):
        return val
    try:
        return datetime.strptime(str(val).strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _serialize_batch(b: PharmacyBatch) -> dict:
    return {
        "id": b.id,
        "medicine_id": b.medicine_id,
        "medicine_name": b.medicine.brand_name if b.medicine else "",
        "batch_number": b.batch_number,
        "expiry_date": b.expiry_date.isoformat() if b.expiry_date else None,
        "quantity_available": int(b.quantity_available or 0),
        "cost_price": float(b.cost_price or 0),
        "retail_price": float(b.retail_price or 0),
        "supplier_name": b.supplier_name or "",
        "is_expired": b.is_expired,
        "expiring_soon": b.expiring_soon,
        "received_at": b.received_at.isoformat() if b.received_at else None,
    }


def _serialize_medicine(med: PharmacyMedicine, include_batches: bool = False) -> dict:
    batches = list(med.batches.all())
    today = timezone.localdate()
    soon_cutoff = today + timedelta(days=30)

    total_stock = sum(int(b.quantity_available or 0) for b in batches)
    active_dates = [b.expiry_date for b in batches if (b.quantity_available or 0) > 0 and b.expiry_date]
    nearest_expiry = min(active_dates) if active_dates else None
    expiring_soon = any(
        b.expiry_date and (b.quantity_available or 0) > 0 and today <= b.expiry_date <= soon_cutoff
        for b in batches
    )
    is_expired = any(
        b.expiry_date and (b.quantity_available or 0) > 0 and b.expiry_date < today
        for b in batches
    )

    data = {
        "id": med.id,
        "brand_name": med.brand_name,
        "generic_name": med.generic_name or "",
        "sku": med.sku,
        "category": med.category,
        "category_label": med.get_category_display(),
        "manufacturer": med.manufacturer or "",
        "dosage_strength": med.dosage_strength or "",
        "requires_prescription": bool(med.requires_prescription),
        "reorder_level": int(med.reorder_level or 0),
        "unit_price": float(med.unit_price or 0),
        "is_active": bool(med.is_active),
        "total_stock": total_stock,
        "is_low_stock": total_stock <= int(med.reorder_level or 0),
        "nearest_expiry": nearest_expiry.isoformat() if nearest_expiry else None,
        "expiring_soon": expiring_soon,
        "is_expired": is_expired,
        "batches_count": len(batches),
        "created_at": med.created_at.isoformat() if med.created_at else None,
        "updated_at": med.updated_at.isoformat() if med.updated_at else None,
    }
    if include_batches:
        data["batches"] = [_serialize_batch(b) for b in sorted(batches, key=lambda x: (x.expiry_date or today, x.id))]
    return data


class PharmacyBaseAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_company(self, request):
        return getattr(request.user, "company", None)


class PharmacyMedicinesAPIView(PharmacyBaseAPIView):
    """GET / POST /api/operations/pharmacy/medicines/"""

    def get(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        qs = (
            PharmacyMedicine.objects.filter(company=company, is_active=True)
            .prefetch_related("batches")
            .order_by("brand_name", "id")
        )

        search = str(request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(brand_name__icontains=search)
                | Q(generic_name__icontains=search)
                | Q(sku__icontains=search)
                | Q(manufacturer__icontains=search)
            )

        category = str(request.query_params.get("category") or "").strip().lower()
        if category and category != "all":
            qs = qs.filter(category=category)

        requires_rx = request.query_params.get("requires_rx")
        if requires_rx is not None and str(requires_rx).strip() != "":
            rx_raw = str(requires_rx).strip().lower()
            if rx_raw in ("1", "true", "yes"):
                qs = qs.filter(requires_prescription=True)
            elif rx_raw in ("0", "false", "no"):
                qs = qs.filter(requires_prescription=False)

        serialized = [_serialize_medicine(m, include_batches=False) for m in qs[:300]]

        low_stock_only = str(request.query_params.get("low_stock") or "").strip().lower() in ("1", "true", "yes")
        if low_stock_only:
            serialized = [m for m in serialized if m["is_low_stock"]]

        expiring_only = str(request.query_params.get("expiring_soon") or "").strip().lower() in ("1", "true", "yes")
        if expiring_only:
            serialized = [m for m in serialized if m["expiring_soon"] or m["is_expired"]]

        return Response({"count": len(serialized), "results": serialized}, status=200)

    def post(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        brand_name = str(request.data.get("brand_name") or "").strip()[:255]
        if not brand_name:
            return Response({"brand_name": "Medicine brand name is required."}, status=400)

        sku = str(request.data.get("sku") or "").strip().upper()[:64]
        if not sku:
            existing_cnt = PharmacyMedicine.objects.filter(company=company).count()
            sku = f"MED-{existing_cnt + 1:04d}"

        cat = str(request.data.get("category") or PharmacyMedicine.CAT_TABLET).strip().lower()
        if cat not in {c[0] for c in PharmacyMedicine.CATEGORY_CHOICES}:
            cat = PharmacyMedicine.CAT_OTHER

        try:
            unit_price = max(Decimal("0.00"), Decimal(str(request.data.get("unit_price") or "0")))
        except Exception:
            unit_price = Decimal("0.00")

        try:
            reorder_level = max(0, int(request.data.get("reorder_level") or 10))
        except (TypeError, ValueError):
            reorder_level = 10

        try:
            med = PharmacyMedicine.objects.create(
                company=company,
                brand_name=brand_name,
                generic_name=str(request.data.get("generic_name") or "").strip()[:255],
                sku=sku,
                category=cat,
                manufacturer=str(request.data.get("manufacturer") or "").strip()[:160],
                dosage_strength=str(request.data.get("dosage_strength") or "").strip()[:80],
                requires_prescription=bool(request.data.get("requires_prescription", False)),
                reorder_level=reorder_level,
                unit_price=unit_price,
                is_active=True,
            )
        except IntegrityError:
            return Response({"sku": f"SKU '{sku}' already exists in your pharmacy."}, status=400)

        return Response(_serialize_medicine(med, include_batches=True), status=201)


class PharmacyMedicineDetailAPIView(PharmacyBaseAPIView):
    """GET / PATCH / DELETE /api/operations/pharmacy/medicines/<pk>/"""

    def get(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        med = get_object_or_404(
            PharmacyMedicine.objects.prefetch_related("batches"),
            pk=pk,
            company=company,
        )
        return Response(_serialize_medicine(med, include_batches=True), status=200)

    def patch(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        med = get_object_or_404(PharmacyMedicine, pk=pk, company=company)

        if "brand_name" in request.data and str(request.data["brand_name"]).strip():
            med.brand_name = str(request.data["brand_name"]).strip()[:255]
        if "generic_name" in request.data:
            med.generic_name = str(request.data["generic_name"] or "").strip()[:255]
        if "sku" in request.data and str(request.data["sku"]).strip():
            med.sku = str(request.data["sku"]).strip().upper()[:64]
        if "category" in request.data:
            cat = str(request.data["category"] or "").strip().lower()
            if cat in {c[0] for c in PharmacyMedicine.CATEGORY_CHOICES}:
                med.category = cat
        if "manufacturer" in request.data:
            med.manufacturer = str(request.data["manufacturer"] or "").strip()[:160]
        if "dosage_strength" in request.data:
            med.dosage_strength = str(request.data["dosage_strength"] or "").strip()[:80]
        if "requires_prescription" in request.data:
            med.requires_prescription = bool(request.data["requires_prescription"])
        if "reorder_level" in request.data and request.data["reorder_level"] not in (None, ""):
            try:
                med.reorder_level = max(0, int(request.data["reorder_level"]))
            except (TypeError, ValueError):
                pass
        if "unit_price" in request.data and request.data["unit_price"] not in (None, ""):
            try:
                med.unit_price = max(Decimal("0.00"), Decimal(str(request.data["unit_price"])))
            except Exception:
                pass
        if "is_active" in request.data:
            med.is_active = bool(request.data["is_active"])

        try:
            med.save()
        except IntegrityError:
            return Response({"sku": f"SKU '{med.sku}' already exists in your pharmacy."}, status=400)

        med = PharmacyMedicine.objects.prefetch_related("batches").get(pk=med.pk)
        return Response(_serialize_medicine(med, include_batches=True), status=200)

    def delete(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        med = get_object_or_404(PharmacyMedicine, pk=pk, company=company)
        med.is_active = False
        med.save(update_fields=["is_active", "updated_at"])
        return Response(status=204)


class PharmacyMedicineBatchesAPIView(PharmacyBaseAPIView):
    """GET / POST /api/operations/pharmacy/medicines/<pk>/batches/"""

    def get(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        med = get_object_or_404(PharmacyMedicine, pk=pk, company=company)
        batches = list(med.batches.all().order_by("expiry_date", "id"))
        return Response({
            "medicine_id": med.id,
            "brand_name": med.brand_name,
            "count": len(batches),
            "results": [_serialize_batch(b) for b in batches],
        }, status=200)

    def post(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        med = get_object_or_404(PharmacyMedicine, pk=pk, company=company)

        batch_number = str(request.data.get("batch_number") or "").strip()[:80]
        if not batch_number:
            return Response({"batch_number": "Batch number is required."}, status=400)

        expiry_date = _parse_date(request.data.get("expiry_date"))
        if not expiry_date:
            return Response({"expiry_date": "Valid expiry_date (YYYY-MM-DD) is required."}, status=400)

        try:
            qty = max(0, int(request.data.get("quantity_available") or 0))
        except (TypeError, ValueError):
            qty = 0

        try:
            cost_price = max(Decimal("0.00"), Decimal(str(request.data.get("cost_price") or "0")))
        except Exception:
            cost_price = Decimal("0.00")

        raw_retail = request.data.get("retail_price")
        if raw_retail not in (None, ""):
            try:
                retail_price = max(Decimal("0.00"), Decimal(str(raw_retail)))
            except Exception:
                retail_price = med.unit_price or Decimal("0.00")
        else:
            retail_price = med.unit_price or Decimal("0.00")

        batch = PharmacyBatch.objects.create(
            company=company,
            medicine=med,
            batch_number=batch_number,
            expiry_date=expiry_date,
            quantity_available=qty,
            cost_price=cost_price,
            retail_price=retail_price,
            supplier_name=str(request.data.get("supplier_name") or "").strip()[:160],
        )
        return Response(_serialize_batch(batch), status=201)


class PharmacyBatchDetailAPIView(PharmacyBaseAPIView):
    """PATCH / DELETE /api/operations/pharmacy/batches/<pk>/"""

    def patch(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        batch = get_object_or_404(PharmacyBatch.objects.select_related("medicine"), pk=pk, company=company)

        if "batch_number" in request.data and str(request.data["batch_number"]).strip():
            batch.batch_number = str(request.data["batch_number"]).strip()[:80]
        if "expiry_date" in request.data:
            parsed = _parse_date(request.data["expiry_date"])
            if parsed:
                batch.expiry_date = parsed
        if "quantity_available" in request.data and request.data["quantity_available"] not in (None, ""):
            try:
                batch.quantity_available = max(0, int(request.data["quantity_available"]))
            except (TypeError, ValueError):
                pass
        if "cost_price" in request.data and request.data["cost_price"] not in (None, ""):
            try:
                batch.cost_price = max(Decimal("0.00"), Decimal(str(request.data["cost_price"])))
            except Exception:
                pass
        if "retail_price" in request.data and request.data["retail_price"] not in (None, ""):
            try:
                batch.retail_price = max(Decimal("0.00"), Decimal(str(request.data["retail_price"])))
            except Exception:
                pass
        if "supplier_name" in request.data:
            batch.supplier_name = str(request.data["supplier_name"] or "").strip()[:160]

        batch.save()
        return Response(_serialize_batch(batch), status=200)

    def delete(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        batch = get_object_or_404(PharmacyBatch, pk=pk, company=company)
        batch.delete()
        return Response(status=204)


class PharmacyInventorySummaryAPIView(PharmacyBaseAPIView):
    """GET /api/operations/pharmacy/inventory-summary/"""

    def get(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        today = timezone.localdate()
        soon_cutoff = today + timedelta(days=30)

        meds = list(
            PharmacyMedicine.objects.filter(company=company, is_active=True).prefetch_related("batches")
        )
        total_medicines = len(meds)
        low_stock_count = 0
        expiring_in_30_days = 0
        expired_batches = 0
        total_inventory_value = Decimal("0.00")

        for med in meds:
            batches = list(med.batches.all())
            med_stock = 0
            for b in batches:
                qty = int(b.quantity_available or 0)
                med_stock += qty
                if qty > 0:
                    unit_val = b.retail_price if (b.retail_price and b.retail_price > 0) else (med.unit_price or Decimal("0.00"))
                    total_inventory_value += Decimal(qty) * unit_val
                    if b.expiry_date:
                        if b.expiry_date < today:
                            expired_batches += 1
                        elif today <= b.expiry_date <= soon_cutoff:
                            expiring_in_30_days += 1
            if med_stock <= int(med.reorder_level or 0):
                low_stock_count += 1

        return Response({
            "total_medicines": total_medicines,
            "low_stock_count": low_stock_count,
            "expiring_in_30_days": expiring_in_30_days,
            "expired_batches": expired_batches,
            "total_inventory_value": float(total_inventory_value.quantize(Decimal("0.01"))),
        }, status=200)


# ============================================================================
# Pharmacy Modules 2–4: Orders/POS (FIFO), Rx Verification & Customers/Refills
# ============================================================================

def _normalize_phone_digits(phone: str) -> str:
    digits = "".join(ch for ch in str(phone or "") if ch.isdigit())
    return digits[-10:] if len(digits) >= 10 else digits


def _next_pharmacy_order_number(company) -> str:
    existing = PharmacyOrder.objects.filter(company=company).values_list("order_number", flat=True)
    max_num = 1000
    for code in existing:
        raw = str(code or "").strip().upper()
        if raw.startswith("RXO-"):
            tail = raw[4:]
            if tail.isdigit():
                max_num = max(max_num, int(tail))
    return f"RXO-{max_num + 1}"


def find_or_create_pharmacy_customer(
    *,
    company,
    full_name: str,
    phone: str,
    email: str = "",
    address: str = "",
):
    clean_phone = str(phone or "").strip()[:50]
    clean_name = str(full_name or "").strip()[:255]
    if not company or not clean_phone:
        return None

    norm = _normalize_phone_digits(clean_phone)
    existing = PharmacyCustomer.objects.filter(company=company, phone=clean_phone).first()
    if not existing and norm:
        for c in PharmacyCustomer.objects.filter(company=company).only("id", "phone", "address"):
            if _normalize_phone_digits(c.phone) == norm:
                existing = PharmacyCustomer.objects.get(pk=c.pk)
                break

    if existing:
        if address and not existing.address:
            existing.address = str(address).strip()
            existing.save(update_fields=["address", "updated_at"])
        return existing

    if not clean_name:
        clean_name = "Walk-in Customer"

    return PharmacyCustomer.objects.create(
        company=company,
        full_name=clean_name,
        phone=clean_phone,
        email=str(email or "").strip()[:254],
        address=str(address or "").strip(),
    )


def _deduct_fifo_stock_for_order(company, order: PharmacyOrder) -> None:
    """
    Deducts stock FIFO (earliest non-expired expiry_date first) using select_for_update().
    Must be called inside transaction.atomic(). Raises ValueError on insufficient stock.
    """
    if order.stock_deducted:
        return
    today = timezone.localdate()
    items = list(order.items.select_related("medicine").all())
    for item in items:
        if not item.medicine_id:
            continue
        needed = int(item.quantity or 0)
        if needed <= 0:
            continue
        batches = list(
            PharmacyBatch.objects.select_for_update()
            .filter(
                company=company,
                medicine_id=item.medicine_id,
                expiry_date__gte=today,
                quantity_available__gt=0,
            )
            .order_by("expiry_date", "id")
        )
        total_avail = sum(int(b.quantity_available or 0) for b in batches)
        if total_avail < needed:
            raise ValueError(
                f"Insufficient non-expired stock for {item.medicine_name} "
                f"(requested {needed}, available {total_avail})."
            )
        remaining = needed
        allocations = []
        first_batch = None
        for b in batches:
            if remaining <= 0:
                break
            take = min(int(b.quantity_available), remaining)
            b.quantity_available = int(b.quantity_available) - take
            b.save(update_fields=["quantity_available"])
            allocations.append({"batch_id": b.id, "batch_number": b.batch_number, "qty": take})
            if first_batch is None:
                first_batch = b
            remaining -= take
        item.batch = first_batch
        item.batch_allocations = allocations
        item.save(update_fields=["batch", "batch_allocations"])

    order.stock_deducted = True
    order.save(update_fields=["stock_deducted", "updated_at"])


def _restore_stock_for_order(company, order: PharmacyOrder) -> None:
    """Restores deducted FIFO batch quantities when an order is cancelled."""
    if not order.stock_deducted:
        return
    items = list(order.items.all())
    for item in items:
        allocs = item.batch_allocations if isinstance(item.batch_allocations, list) else []
        if allocs:
            for a in allocs:
                bid = a.get("batch_id")
                qty = int(a.get("qty") or 0)
                if bid and qty > 0:
                    batch = PharmacyBatch.objects.select_for_update().filter(company=company, pk=bid).first()
                    if batch:
                        batch.quantity_available = int(batch.quantity_available or 0) + qty
                        batch.save(update_fields=["quantity_available"])
        elif item.batch_id and item.quantity > 0:
            batch = PharmacyBatch.objects.select_for_update().filter(company=company, pk=item.batch_id).first()
            if batch:
                batch.quantity_available = int(batch.quantity_available or 0) + int(item.quantity)
                batch.save(update_fields=["quantity_available"])
    order.stock_deducted = False
    order.save(update_fields=["stock_deducted", "updated_at"])


def create_pharmacy_order_atomic(
    *,
    company,
    items_payload: list,
    customer_name: str,
    customer_phone: str = "",
    delivery_address: str = "",
    order_type: str = PharmacyOrder.TYPE_WALK_IN,
    source: str = PharmacyOrder.SRC_POS,
    discount=Decimal("0.00"),
    delivery_fee=Decimal("0.00"),
    payment_status: str = PharmacyOrder.PAYMENT_UNPAID,
    payment_method: str = PharmacyOrder.METHOD_CASH,
    notes: str = "",
    rx_image_url: str = "",
    rx_doctor_name: str = "",
    rx_preapproved: bool = False,
) -> PharmacyOrder:
    """
    Atomically creates a PharmacyOrder + PharmacyOrderItems:
    - Auto-finds or creates PharmacyCustomer by normalized phone.
    - Enforces Rx compliance: non-POS orders with requires_prescription items enter 'awaiting_rx'
      without deducting stock until pharmacist approval.
    - Deducts FIFO non-expired batch stock immediately for OTC or POS walk-in orders.
    """
    if not items_payload or not isinstance(items_payload, list):
        raise ValueError("At least one medicine item is required.")

    valid_types = {c[0] for c in PharmacyOrder.ORDER_TYPE_CHOICES}
    otype = order_type if order_type in valid_types else PharmacyOrder.TYPE_WALK_IN

    valid_sources = {c[0] for c in PharmacyOrder.SOURCE_CHOICES}
    src = source if source in valid_sources else PharmacyOrder.SRC_POS

    valid_pay = {c[0] for c in PharmacyOrder.PAYMENT_STATUS_CHOICES}
    pstatus = payment_status if payment_status in valid_pay else PharmacyOrder.PAYMENT_UNPAID

    valid_methods = {c[0] for c in PharmacyOrder.PAYMENT_METHOD_CHOICES}
    pmethod = payment_method if payment_method in valid_methods else PharmacyOrder.METHOD_CASH

    try:
        disc = max(Decimal("0.00"), Decimal(str(discount or "0")))
    except Exception:
        disc = Decimal("0.00")
    try:
        del_fee = max(Decimal("0.00"), Decimal(str(delivery_fee or "0")))
    except Exception:
        del_fee = Decimal("0.00")

    with transaction.atomic():
        Company.objects.select_for_update().get(pk=company.pk)
        order_num = _next_pharmacy_order_number(company)

        customer = None
        if str(customer_phone or "").strip():
            customer = find_or_create_pharmacy_customer(
                company=company,
                full_name=customer_name,
                phone=customer_phone,
                address=delivery_address,
            )

        resolved_items = []
        subtotal = Decimal("0.00")
        any_rx = False
        for row in items_payload:
            med_id = row.get("medicine_id") or row.get("medicine")
            qty = max(1, int(row.get("quantity") or 1))
            med = PharmacyMedicine.objects.filter(company=company, pk=med_id, is_active=True).first()
            if not med:
                raise ValueError(f"Medicine id={med_id} not found in your pharmacy.")
            unit_p = (
                Decimal(str(row["unit_price"]))
                if row.get("unit_price") not in (None, "")
                else (med.unit_price or Decimal("0.00"))
            )
            line_tot = (unit_p * Decimal(qty)).quantize(Decimal("0.01"))
            subtotal += line_tot
            if med.requires_prescription:
                any_rx = True
            resolved_items.append((med, qty, unit_p, line_tot))

        total_amount = max(Decimal("0.00"), (subtotal - disc + del_fee).quantize(Decimal("0.01")))

        needs_rx_hold = bool(any_rx and src != PharmacyOrder.SRC_POS and not rx_preapproved)
        if needs_rx_hold:
            initial_status = PharmacyOrder.STATUS_AWAITING_RX
        elif src == PharmacyOrder.SRC_POS and otype == PharmacyOrder.TYPE_WALK_IN and pstatus == PharmacyOrder.PAYMENT_PAID:
            initial_status = PharmacyOrder.STATUS_COMPLETED
        else:
            initial_status = PharmacyOrder.STATUS_PENDING

        order = PharmacyOrder.objects.create(
            company=company,
            order_number=order_num,
            customer=customer,
            customer_name=str(customer_name or "Walk-in Customer").strip()[:255],
            customer_phone=str(customer_phone or "").strip()[:50],
            delivery_address=str(delivery_address or "").strip(),
            order_type=otype,
            source=src,
            status=initial_status,
            requires_rx=any_rx,
            stock_deducted=False,
            subtotal=subtotal,
            discount=disc,
            delivery_fee=del_fee,
            total_amount=total_amount,
            payment_status=pstatus,
            payment_method=pmethod,
            notes=str(notes or "").strip(),
        )

        for med, qty, unit_p, line_tot in resolved_items:
            PharmacyOrderItem.objects.create(
                order=order,
                medicine=med,
                medicine_name=med.brand_name,
                quantity=qty,
                unit_price=unit_p,
                line_total=line_tot,
                requires_prescription=med.requires_prescription,
            )

        if needs_rx_hold:
            if rx_image_url or any_rx:
                PharmacyPrescriptionUpload.objects.create(
                    company=company,
                    order=order,
                    customer=customer,
                    customer_name=order.customer_name,
                    customer_phone=order.customer_phone,
                    image_url=str(rx_image_url or "").strip(),
                    doctor_name=str(rx_doctor_name or "").strip()[:160],
                    status=PharmacyPrescriptionUpload.STATUS_PENDING,
                )
        else:
            _deduct_fifo_stock_for_order(company, order)

    return PharmacyOrder.objects.select_related("customer", "company").prefetch_related("items", "rx_uploads").get(pk=order.pk)


def _serialize_pharmacy_order(order: PharmacyOrder, include_pharmacy_meta: bool = False) -> dict:
    items = [
        {
            "id": it.id,
            "medicine_id": it.medicine_id,
            "batch_id": it.batch_id,
            "batch_allocations": it.batch_allocations or [],
            "medicine_name": it.medicine_name,
            "quantity": int(it.quantity or 0),
            "unit_price": float(it.unit_price or 0),
            "line_total": float(it.line_total or 0),
            "requires_prescription": bool(it.requires_prescription),
        }
        for it in order.items.all()
    ]
    data = {
        "id": order.id,
        "order_number": order.order_number,
        "customer_id": order.customer_id,
        "customer_name": order.customer_name,
        "customer_phone": order.customer_phone or "",
        "delivery_address": order.delivery_address or "",
        "order_type": order.order_type,
        "order_type_label": order.get_order_type_display(),
        "source": order.source,
        "source_label": order.get_source_display(),
        "status": order.status,
        "status_label": order.get_status_display(),
        "requires_rx": bool(order.requires_rx),
        "stock_deducted": bool(order.stock_deducted),
        "subtotal": float(order.subtotal or 0),
        "discount": float(order.discount or 0),
        "delivery_fee": float(order.delivery_fee or 0),
        "total_amount": float(order.total_amount or 0),
        "payment_status": order.payment_status,
        "payment_method": order.payment_method,
        "payment_method_label": order.get_payment_method_display(),
        "notes": order.notes or "",
        "items": items,
        "items_count": len(items),
        "created_at": order.created_at.isoformat() if order.created_at else None,
        "updated_at": order.updated_at.isoformat() if order.updated_at else None,
    }
    if include_pharmacy_meta and order.company:
        data["pharmacy"] = {
            "name": order.company.name,
            "phone": getattr(order.company, "phone", "") or getattr(order.company, "agent_support_phone", "") or "",
            "address": getattr(order.company, "address", "") or "",
        }
    return data


def _serialize_rx_upload(rx: PharmacyPrescriptionUpload) -> dict:
    order_items = []
    if rx.order:
        order_items = [
            {
                "medicine_name": it.medicine_name,
                "quantity": int(it.quantity or 0),
                "unit_price": float(it.unit_price or 0),
                "requires_prescription": bool(it.requires_prescription),
            }
            for it in rx.order.items.all()
        ]
    return {
        "id": rx.id,
        "order_id": rx.order_id,
        "order_number": rx.order.order_number if rx.order else "",
        "order_status": rx.order.status if rx.order else "",
        "order_total": float(rx.order.total_amount or 0) if rx.order else 0.0,
        "order_items": order_items,
        "customer_id": rx.customer_id,
        "customer_name": rx.customer_name,
        "customer_phone": rx.customer_phone or "",
        "image_url": rx.image_url or "",
        "doctor_name": rx.doctor_name or "",
        "status": rx.status,
        "status_label": rx.get_status_display(),
        "reviewed_by_name": (rx.reviewed_by.get_full_name() or rx.reviewed_by.username) if rx.reviewed_by else "",
        "review_notes": rx.review_notes or "",
        "reviewed_at": rx.reviewed_at.isoformat() if rx.reviewed_at else None,
        "created_at": rx.created_at.isoformat() if rx.created_at else None,
    }


def _serialize_pharmacy_customer(c: PharmacyCustomer, orders_count: int = None) -> dict:
    return {
        "id": c.id,
        "full_name": c.full_name,
        "phone": c.phone,
        "email": c.email or "",
        "address": c.address or "",
        "allergies": c.allergies or "",
        "chronic_conditions": c.chronic_conditions or "",
        "orders_count": orders_count if orders_count is not None else c.orders.count(),
        "created_at": c.created_at.isoformat() if c.created_at else None,
        "updated_at": c.updated_at.isoformat() if c.updated_at else None,
    }


def _serialize_refill(r: PharmacyRefillReminder) -> dict:
    today = timezone.localdate()
    return {
        "id": r.id,
        "customer_id": r.customer_id,
        "customer_name": r.customer.full_name if r.customer else "",
        "customer_phone": r.customer.phone if r.customer else "",
        "medicine_id": r.medicine_id,
        "medicine_name": r.medicine.brand_name if r.medicine else "",
        "dosage_days": int(r.dosage_days or 30),
        "next_refill_date": r.next_refill_date.isoformat() if r.next_refill_date else None,
        "is_due": bool(r.next_refill_date and r.next_refill_date <= today and r.status == PharmacyRefillReminder.STATUS_UPCOMING),
        "status": r.status,
        "status_label": r.get_status_display(),
        "created_at": r.created_at.isoformat() if r.created_at else None,
    }


class PharmacyOrdersAPIView(PharmacyBaseAPIView):
    """GET / POST /api/operations/pharmacy/orders/"""

    def get(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        qs = PharmacyOrder.objects.filter(company=company).select_related("customer", "company").prefetch_related("items")

        status_param = str(request.query_params.get("status") or "").strip().lower()
        if status_param and status_param != "all":
            if status_param == "active":
                qs = qs.filter(status__in=[PharmacyOrder.STATUS_PENDING, PharmacyOrder.STATUS_RX_APPROVED, PharmacyOrder.STATUS_PACKED])
            else:
                qs = qs.filter(status=status_param)

        order_type = str(request.query_params.get("order_type") or "").strip().lower()
        if order_type and order_type != "all":
            qs = qs.filter(order_type=order_type)

        search = str(request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(order_number__icontains=search)
                | Q(customer_name__icontains=search)
                | Q(customer_phone__icontains=search)
            )

        orders = list(qs.order_by("-created_at", "-id")[:250])

        today = timezone.localdate()
        all_qs = PharmacyOrder.objects.filter(company=company)
        today_qs = all_qs.filter(created_at__date=today)
        summary = {
            "today_orders": today_qs.exclude(status=PharmacyOrder.STATUS_CANCELLED).count(),
            "awaiting_rx": all_qs.filter(status=PharmacyOrder.STATUS_AWAITING_RX).count(),
            "ready_or_delivery": all_qs.filter(
                status__in=[PharmacyOrder.STATUS_PACKED, PharmacyOrder.STATUS_OUT_FOR_DELIVERY]
            ).count(),
            "today_revenue": float(
                today_qs.filter(payment_status=PharmacyOrder.PAYMENT_PAID)
                .exclude(status__in=[PharmacyOrder.STATUS_CANCELLED, PharmacyOrder.STATUS_RX_REJECTED])
                .aggregate(total=Sum("total_amount"))
                .get("total")
                or Decimal("0.00")
            ),
        }

        return Response({
            "count": len(orders),
            "summary": summary,
            "results": [_serialize_pharmacy_order(o, include_pharmacy_meta=True) for o in orders],
        }, status=200)

    def post(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        try:
            order = create_pharmacy_order_atomic(
                company=company,
                items_payload=request.data.get("items") or [],
                customer_name=request.data.get("customer_name") or "Walk-in Customer",
                customer_phone=request.data.get("customer_phone") or "",
                delivery_address=request.data.get("delivery_address") or "",
                order_type=str(request.data.get("order_type") or PharmacyOrder.TYPE_WALK_IN).strip().lower(),
                source=str(request.data.get("source") or PharmacyOrder.SRC_POS).strip().lower(),
                discount=request.data.get("discount") or 0,
                delivery_fee=request.data.get("delivery_fee") or 0,
                payment_status=str(request.data.get("payment_status") or PharmacyOrder.PAYMENT_UNPAID).strip().lower(),
                payment_method=str(request.data.get("payment_method") or PharmacyOrder.METHOD_CASH).strip().lower(),
                notes=request.data.get("notes") or "",
                rx_image_url=request.data.get("rx_image_url") or "",
                rx_doctor_name=request.data.get("rx_doctor_name") or "",
                rx_preapproved=bool(request.data.get("rx_preapproved", False)),
            )
        except ValueError as ve:
            return Response({"detail": str(ve)}, status=400)

        return Response(_serialize_pharmacy_order(order, include_pharmacy_meta=True), status=201)


class PharmacyOrderDetailAPIView(PharmacyBaseAPIView):
    """GET / PATCH / DELETE /api/operations/pharmacy/orders/<pk>/"""

    def get(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        order = get_object_or_404(
            PharmacyOrder.objects.select_related("customer", "company").prefetch_related("items"),
            pk=pk,
            company=company,
        )
        return Response(_serialize_pharmacy_order(order, include_pharmacy_meta=True), status=200)

    def patch(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        with transaction.atomic():
            order = get_object_or_404(
                PharmacyOrder.objects.select_for_update(),
                pk=pk,
                company=company,
            )
            if "status" in request.data:
                next_st = str(request.data["status"] or "").strip().lower()
                if next_st not in {c[0] for c in PharmacyOrder.STATUS_CHOICES}:
                    return Response({"status": "Invalid order status."}, status=400)
                if next_st in (PharmacyOrder.STATUS_CANCELLED, PharmacyOrder.STATUS_RX_REJECTED) and order.stock_deducted:
                    _restore_stock_for_order(company, order)
                order.status = next_st
            if "payment_status" in request.data:
                ps = str(request.data["payment_status"] or "").strip().lower()
                if ps in {c[0] for c in PharmacyOrder.PAYMENT_STATUS_CHOICES}:
                    order.payment_status = ps
            if "payment_method" in request.data:
                pm = str(request.data["payment_method"] or "").strip().lower()
                if pm in {c[0] for c in PharmacyOrder.PAYMENT_METHOD_CHOICES}:
                    order.payment_method = pm
            if "notes" in request.data:
                order.notes = str(request.data["notes"] or "").strip()
            order.save()

        order = PharmacyOrder.objects.select_related("customer", "company").prefetch_related("items").get(pk=order.pk)
        return Response(_serialize_pharmacy_order(order, include_pharmacy_meta=True), status=200)


class PharmacyPrescriptionsQueueAPIView(PharmacyBaseAPIView):
    """GET / POST /api/operations/pharmacy/prescriptions/"""

    def get(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        qs = (
            PharmacyPrescriptionUpload.objects.filter(company=company)
            .select_related("order", "customer", "reviewed_by")
            .prefetch_related("order__items")
        )
        status_param = str(request.query_params.get("status") or "").strip().lower()
        if status_param == "pending_review":
            status_param = PharmacyPrescriptionUpload.STATUS_PENDING
        if status_param and status_param != "all":
            qs = qs.filter(status=status_param)

        items = list(qs.order_by("-created_at", "-id")[:200])
        return Response({
            "count": len(items),
            "results": [_serialize_rx_upload(rx) for rx in items],
        }, status=200)

    def post(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        customer_name = str(request.data.get("customer_name") or "").strip()
        customer_phone = str(request.data.get("customer_phone") or "").strip()
        if not customer_name:
            return Response({"customer_name": "Customer name is required."}, status=400)

        order = None
        order_id = request.data.get("order_id")
        if order_id:
            order = PharmacyOrder.objects.filter(company=company, pk=order_id).first()

        customer = None
        customer_id = request.data.get("customer_id")
        if customer_id:
            customer = PharmacyCustomer.objects.filter(company=company, pk=customer_id).first()
        elif customer_phone:
            customer = find_or_create_pharmacy_customer(
                company=company, full_name=customer_name, phone=customer_phone
            )

        rx = PharmacyPrescriptionUpload.objects.create(
            company=company,
            order=order,
            customer=customer,
            customer_name=customer_name[:255],
            customer_phone=customer_phone[:50],
            image_url=str(request.data.get("image_url") or "").strip(),
            doctor_name=str(request.data.get("doctor_name") or "").strip()[:160],
            status=PharmacyPrescriptionUpload.STATUS_PENDING,
        )
        rx = PharmacyPrescriptionUpload.objects.select_related("order", "customer", "reviewed_by").prefetch_related("order__items").get(pk=rx.pk)
        return Response(_serialize_rx_upload(rx), status=201)


class PharmacyPrescriptionReviewAPIView(PharmacyBaseAPIView):
    """POST /api/operations/pharmacy/prescriptions/<pk>/review/"""

    def post(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        action = str(request.data.get("action") or "").strip().lower()
        if action not in ("approve", "reject"):
            return Response({"action": "Choose 'approve' or 'reject'."}, status=400)

        review_notes = str(request.data.get("review_notes") or "").strip()

        try:
            with transaction.atomic():
                rx = get_object_or_404(
                    PharmacyPrescriptionUpload.objects.select_for_update(),
                    pk=pk,
                    company=company,
                )
                rx.reviewed_by = request.user
                rx.review_notes = review_notes
                rx.reviewed_at = timezone.now()

                if action == "approve":
                    rx.status = PharmacyPrescriptionUpload.STATUS_APPROVED
                    if rx.order_id:
                        order = PharmacyOrder.objects.select_for_update().get(pk=rx.order_id, company=company)
                        _deduct_fifo_stock_for_order(company, order)
                        order.status = PharmacyOrder.STATUS_RX_APPROVED
                        order.save(update_fields=["status", "updated_at"])
                else:
                    rx.status = PharmacyPrescriptionUpload.STATUS_REJECTED
                    if rx.order_id:
                        order = PharmacyOrder.objects.select_for_update().get(pk=rx.order_id, company=company)
                        if order.stock_deducted:
                            _restore_stock_for_order(company, order)
                        order.status = PharmacyOrder.STATUS_RX_REJECTED
                        if review_notes:
                            order.notes = f"{order.notes} | Rx Rejected: {review_notes}".strip(" |")
                        order.save(update_fields=["status", "notes", "updated_at"])

                rx.save()
        except ValueError as ve:
            return Response({"detail": str(ve)}, status=400)

        rx = PharmacyPrescriptionUpload.objects.select_related("order", "customer", "reviewed_by").prefetch_related("order__items").get(pk=rx.pk)
        return Response(_serialize_rx_upload(rx), status=200)


class PharmacyCustomersAPIView(PharmacyBaseAPIView):
    """GET / POST /api/operations/pharmacy/customers/"""

    def get(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        qs = PharmacyCustomer.objects.filter(company=company)
        search = str(request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(full_name__icontains=search)
                | Q(phone__icontains=search)
                | Q(email__icontains=search)
            )
        items = list(qs.order_by("-created_at", "full_name")[:250])
        return Response({
            "count": len(items),
            "results": [_serialize_pharmacy_customer(c) for c in items],
        }, status=200)

    def post(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        full_name = str(request.data.get("full_name") or "").strip()
        phone = str(request.data.get("phone") or "").strip()
        if not full_name:
            return Response({"full_name": "Customer name is required."}, status=400)
        if not phone:
            return Response({"phone": "Phone number is required."}, status=400)

        customer = PharmacyCustomer.objects.create(
            company=company,
            full_name=full_name[:255],
            phone=phone[:50],
            email=str(request.data.get("email") or "").strip()[:254],
            address=str(request.data.get("address") or "").strip(),
            allergies=str(request.data.get("allergies") or "").strip(),
            chronic_conditions=str(request.data.get("chronic_conditions") or "").strip(),
        )
        return Response(_serialize_pharmacy_customer(customer, orders_count=0), status=201)


class PharmacyCustomerDetailAPIView(PharmacyBaseAPIView):
    """GET / PATCH / DELETE /api/operations/pharmacy/customers/<pk>/"""

    def get(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        customer = get_object_or_404(PharmacyCustomer, pk=pk, company=company)
        orders = list(
            PharmacyOrder.objects.filter(company=company, customer=customer)
            .prefetch_related("items")
            .order_by("-created_at")[:50]
        )
        rx_uploads = list(
            PharmacyPrescriptionUpload.objects.filter(company=company, customer=customer)
            .select_related("order", "reviewed_by")
            .prefetch_related("order__items")
            .order_by("-created_at")[:30]
        )
        refills = list(
            PharmacyRefillReminder.objects.filter(company=company, customer=customer)
            .select_related("medicine", "customer")
            .order_by("next_refill_date")[:30]
        )
        payload = _serialize_pharmacy_customer(customer, orders_count=len(orders))
        payload["orders"] = [_serialize_pharmacy_order(o) for o in orders]
        payload["rx_uploads"] = [_serialize_rx_upload(rx) for rx in rx_uploads]
        payload["refill_reminders"] = [_serialize_refill(r) for r in refills]
        return Response(payload, status=200)

    def patch(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        customer = get_object_or_404(PharmacyCustomer, pk=pk, company=company)
        for field in ("full_name", "phone", "email", "address", "allergies", "chronic_conditions"):
            if field in request.data:
                setattr(customer, field, str(request.data[field] or "").strip())
        customer.save()
        return Response(_serialize_pharmacy_customer(customer), status=200)

    def delete(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        customer = get_object_or_404(PharmacyCustomer, pk=pk, company=company)
        customer.delete()
        return Response(status=204)


class PharmacyRefillsAPIView(PharmacyBaseAPIView):
    """GET / POST / PATCH /api/operations/pharmacy/refills/"""

    def get(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        qs = PharmacyRefillReminder.objects.filter(company=company).select_related("customer", "medicine")
        status_param = str(request.query_params.get("status") or "").strip().lower()
        if status_param == "pending_review":
            status_param = PharmacyPrescriptionUpload.STATUS_PENDING
        if status_param and status_param != "all":
            qs = qs.filter(status=status_param)
        customer_id = request.query_params.get("customer_id")
        if customer_id:
            qs = qs.filter(customer_id=customer_id)
        items = list(qs.order_by("next_refill_date", "id")[:200])
        return Response({"count": len(items), "results": [_serialize_refill(r) for r in items]}, status=200)

    def post(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        cust_id = request.data.get("customer_id")
        med_id = request.data.get("medicine_id")
        customer = PharmacyCustomer.objects.filter(company=company, pk=cust_id).first()
        if not customer:
            return Response({"customer_id": "Customer not found in your pharmacy."}, status=404)
        medicine = PharmacyMedicine.objects.filter(company=company, pk=med_id).first()
        if not medicine:
            return Response({"medicine_id": "Medicine not found in your pharmacy."}, status=404)

        try:
            dosage_days = max(1, min(365, int(request.data.get("dosage_days") or 30)))
        except (TypeError, ValueError):
            dosage_days = 30

        next_date = _parse_date(request.data.get("next_refill_date")) or (
            timezone.localdate() + timedelta(days=dosage_days)
        )
        reminder = PharmacyRefillReminder.objects.create(
            company=company,
            customer=customer,
            medicine=medicine,
            dosage_days=dosage_days,
            next_refill_date=next_date,
            status=PharmacyRefillReminder.STATUS_UPCOMING,
        )
        reminder = PharmacyRefillReminder.objects.select_related("customer", "medicine").get(pk=reminder.pk)
        return Response(_serialize_refill(reminder), status=201)

    def patch(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        rid = request.data.get("id")
        if not rid:
            return Response({"id": "Reminder id is required."}, status=400)
        reminder = get_object_or_404(PharmacyRefillReminder.objects.select_related("customer", "medicine"), pk=rid, company=company)
        if "status" in request.data:
            st = str(request.data["status"] or "").strip().lower()
            if st in {c[0] for c in PharmacyRefillReminder.STATUS_CHOICES}:
                reminder.status = st
        if "next_refill_date" in request.data:
            parsed = _parse_date(request.data["next_refill_date"])
            if parsed:
                reminder.next_refill_date = parsed
        if "dosage_days" in request.data and request.data["dosage_days"] not in (None, ""):
            try:
                reminder.dosage_days = max(1, min(365, int(request.data["dosage_days"])))
            except (TypeError, ValueError):
                pass
        reminder.save()
        return Response(_serialize_refill(reminder), status=200)


class PharmacyRefillDetailAPIView(PharmacyBaseAPIView):
    """PATCH / DELETE /api/operations/pharmacy/refills/<pk>/"""

    def patch(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        reminder = get_object_or_404(PharmacyRefillReminder.objects.select_related("customer", "medicine"), pk=pk, company=company)
        if "status" in request.data:
            st = str(request.data["status"] or "").strip().lower()
            if st in {c[0] for c in PharmacyRefillReminder.STATUS_CHOICES}:
                reminder.status = st
        if "next_refill_date" in request.data:
            parsed = _parse_date(request.data["next_refill_date"])
            if parsed:
                reminder.next_refill_date = parsed
        reminder.save()
        return Response(_serialize_refill(reminder), status=200)

    def delete(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        reminder = get_object_or_404(PharmacyRefillReminder, pk=pk, company=company)
        reminder.delete()
        return Response(status=204)


class PharmacyDashboardSummaryAPIView(PharmacyBaseAPIView):
    """GET /api/operations/pharmacy/dashboard-summary/?period=today|7d|30d"""

    def get(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        period = str(request.query_params.get("period") or "7d").strip().lower()
        today = timezone.localdate()
        if period == "today":
            days_count = 1
        elif period == "30d":
            days_count = 30
        else:
            period = "7d"
            days_count = 7

        start_date = today - timedelta(days=days_count - 1)
        soon_cutoff = today + timedelta(days=30)

        period_orders_qs = PharmacyOrder.objects.filter(
            company=company,
            created_at__date__gte=start_date,
            created_at__date__lte=today,
        )
        valid_orders_qs = period_orders_qs.exclude(
            status__in=[PharmacyOrder.STATUS_CANCELLED, PharmacyOrder.STATUS_RX_REJECTED]
        )

        total_revenue = (
            valid_orders_qs.aggregate(total=Sum("total_amount")).get("total") or Decimal("0.00")
        )
        paid_revenue = (
            valid_orders_qs.filter(payment_status=PharmacyOrder.PAYMENT_PAID)
            .aggregate(total=Sum("total_amount"))
            .get("total")
            or Decimal("0.00")
        )
        total_orders = valid_orders_qs.count()

        awaiting_rx_count = PharmacyOrder.objects.filter(
            company=company, status=PharmacyOrder.STATUS_AWAITING_RX
        ).count()

        # Live Inventory Alerts (low stock + expiring soon within 30 days)
        meds = list(
            PharmacyMedicine.objects.filter(company=company, is_active=True).prefetch_related("batches")
        )
        low_stock_alerts = []
        expiring_soon_alerts = []
        for med in meds:
            non_exp_stock = 0
            for b in med.batches.all():
                qty = int(b.quantity_available or 0)
                if qty <= 0:
                    continue
                if b.expiry_date and b.expiry_date >= today:
                    non_exp_stock += qty
                    if b.expiry_date <= soon_cutoff:
                        expiring_soon_alerts.append({
                            "id": b.id,
                            "medicine_id": med.id,
                            "medicine_name": med.brand_name,
                            "batch_number": b.batch_number,
                            "expiry_date": b.expiry_date.isoformat(),
                            "quantity_available": qty,
                            "days_left": (b.expiry_date - today).days,
                        })
            if non_exp_stock <= int(med.reorder_level or 0):
                low_stock_alerts.append({
                    "id": med.id,
                    "brand_name": med.brand_name,
                    "sku": med.sku,
                    "total_stock": non_exp_stock,
                    "reorder_level": int(med.reorder_level or 0),
                })

        low_stock_alerts.sort(key=lambda x: x["total_stock"])
        expiring_soon_alerts.sort(key=lambda x: x["days_left"])

        upcoming_refills_count = PharmacyRefillReminder.objects.filter(
            company=company, status=PharmacyRefillReminder.STATUS_UPCOMING
        ).count()

        # Daily sales trend array
        daily_map = {}
        for i in range(days_count):
            d = start_date + timedelta(days=i)
            daily_map[d.isoformat()] = {
                "date": d.isoformat(),
                "label": d.strftime("%d %b"),
                "orders": 0,
                "revenue": 0.0,
            }
        for o in valid_orders_qs.only("created_at", "total_amount"):
            d_key = timezone.localdate(o.created_at).isoformat() if o.created_at else today.isoformat()
            if d_key in daily_map:
                daily_map[d_key]["orders"] += 1
                daily_map[d_key]["revenue"] = round(
                    daily_map[d_key]["revenue"] + float(o.total_amount or 0), 2
                )
        daily_sales = list(daily_map.values())

        # Top 5 selling medicines in the period
        top_items_qs = (
            PharmacyOrderItem.objects.filter(
                order__company=company,
                order__created_at__date__gte=start_date,
                order__created_at__date__lte=today,
            )
            .exclude(
                order__status__in=[PharmacyOrder.STATUS_CANCELLED, PharmacyOrder.STATUS_RX_REJECTED]
            )
            .values("medicine_id", "medicine_name")
            .annotate(quantity_sold=Sum("quantity"), revenue=Sum("line_total"))
            .order_by("-quantity_sold", "-revenue")[:5]
        )
        top_selling_medicines = [
            {
                "medicine_id": row["medicine_id"],
                "medicine_name": row["medicine_name"],
                "quantity_sold": int(row["quantity_sold"] or 0),
                "revenue": float(row["revenue"] or 0),
            }
            for row in top_items_qs
        ]

        # Breakdown by status & source
        orders_by_status = {}
        for row in period_orders_qs.values("status").annotate(cnt=Count("id")):
            orders_by_status[row["status"]] = int(row["cnt"] or 0)

        orders_by_source = {
            PharmacyOrder.SRC_POS: 0,
            PharmacyOrder.SRC_WHATSAPP: 0,
            PharmacyOrder.SRC_WEB_AGENT: 0,
            PharmacyOrder.SRC_DASHBOARD: 0,
        }
        for row in period_orders_qs.values("source").annotate(cnt=Count("id")):
            orders_by_source[row["source"]] = int(row["cnt"] or 0)

        return Response({
            "period": period,
            "start_date": start_date.isoformat(),
            "end_date": today.isoformat(),
            "kpis": {
                "total_revenue": float(total_revenue),
                "paid_revenue": float(paid_revenue),
                "total_orders": total_orders,
                "awaiting_rx_count": awaiting_rx_count,
                "low_stock_count": len(low_stock_alerts),
                "expiring_soon_count": len(expiring_soon_alerts),
                "upcoming_refills_count": upcoming_refills_count,
            },
            "daily_sales": daily_sales,
            "top_selling_medicines": top_selling_medicines,
            "orders_by_status": orders_by_status,
            "orders_by_source": orders_by_source,
            "low_stock_alerts": low_stock_alerts[:5],
            "expiring_soon_alerts": expiring_soon_alerts[:5],
        }, status=200)


class PharmacyReportsAPIView(PharmacyBaseAPIView):
    """GET /api/operations/pharmacy/reports/?period=7d|30d|90d"""

    def get(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        period = str(request.query_params.get("period") or "30d").strip().lower()
        today = timezone.localdate()
        if period == "7d":
            days_count = 7
        elif period == "90d":
            days_count = 90
        else:
            period = "30d"
            days_count = 30

        start_date = today - timedelta(days=days_count - 1)
        soon_cutoff = today + timedelta(days=30)

        valid_orders = list(
            PharmacyOrder.objects.filter(
                company=company,
                created_at__date__gte=start_date,
                created_at__date__lte=today,
            )
            .exclude(status__in=[PharmacyOrder.STATUS_CANCELLED, PharmacyOrder.STATUS_RX_REJECTED])
            .prefetch_related("items__medicine", "items__batch")
        )

        # Fallback batch cost map per medicine_id when item.batch is null
        med_cost_map = {}
        for b in PharmacyBatch.objects.filter(company=company, cost_price__gt=0).order_by("expiry_date", "id"):
            if b.medicine_id not in med_cost_map:
                med_cost_map[b.medicine_id] = b.cost_price

        gross_revenue = Decimal("0.00")
        estimated_cogs = Decimal("0.00")
        paid_orders = 0
        paid_revenue = Decimal("0.00")
        unpaid_orders = 0
        unpaid_revenue = Decimal("0.00")

        cat_labels = dict(PharmacyMedicine.CATEGORY_CHOICES)
        src_labels = dict(PharmacyOrder.SOURCE_CHOICES)

        cat_agg = {}
        src_agg = {
            k: {"source": k, "label": src_labels.get(k, k), "orders": 0, "revenue": Decimal("0.00")}
            for k in (
                PharmacyOrder.SRC_POS,
                PharmacyOrder.SRC_WHATSAPP,
                PharmacyOrder.SRC_WEB_AGENT,
                PharmacyOrder.SRC_DASHBOARD,
            )
        }
        med_agg = {}

        for o in valid_orders:
            amt = o.total_amount or Decimal("0.00")
            gross_revenue += amt
            if o.payment_status == PharmacyOrder.PAYMENT_PAID:
                paid_orders += 1
                paid_revenue += amt
            else:
                unpaid_orders += 1
                unpaid_revenue += amt

            s_key = o.source if o.source in src_agg else PharmacyOrder.SRC_DASHBOARD
            src_agg[s_key]["orders"] += 1
            src_agg[s_key]["revenue"] += amt

            for it in o.items.all():
                qty = int(it.quantity or 0)
                line_rev = it.line_total or Decimal("0.00")
                unit_cost = Decimal("0.00")
                if it.batch and it.batch.cost_price and it.batch.cost_price > 0:
                    unit_cost = it.batch.cost_price
                elif it.medicine_id in med_cost_map:
                    unit_cost = med_cost_map[it.medicine_id]
                estimated_cogs += unit_cost * Decimal(qty)

                cat_key = it.medicine.category if it.medicine else "other"
                if cat_key not in cat_agg:
                    cat_agg[cat_key] = {
                        "category": cat_key,
                        "label": cat_labels.get(cat_key, cat_key.title()),
                        "units_sold": 0,
                        "revenue": Decimal("0.00"),
                    }
                cat_agg[cat_key]["units_sold"] += qty
                cat_agg[cat_key]["revenue"] += line_rev

                m_key = it.medicine_id or it.medicine_name
                if m_key not in med_agg:
                    med_agg[m_key] = {
                        "medicine_id": it.medicine_id,
                        "medicine_name": it.medicine_name,
                        "category": cat_labels.get(cat_key, cat_key.title()),
                        "quantity_sold": 0,
                        "revenue": Decimal("0.00"),
                    }
                med_agg[m_key]["quantity_sold"] += qty
                med_agg[m_key]["revenue"] += line_rev

        total_orders = len(valid_orders)
        avg_order_value = (gross_revenue / Decimal(total_orders)) if total_orders > 0 else Decimal("0.00")
        estimated_profit = gross_revenue - estimated_cogs

        # Expiry Risk Report (batches expiring within 30 days with stock > 0)
        exp_batches = (
            PharmacyBatch.objects.filter(
                company=company,
                quantity_available__gt=0,
                expiry_date__gte=today,
                expiry_date__lte=soon_cutoff,
            )
            .select_related("medicine")
            .order_by("expiry_date", "id")
        )
        expiry_risk_report = []
        expiry_risk_value = Decimal("0.00")
        for b in exp_batches:
            unit_ret = b.retail_price if (b.retail_price and b.retail_price > 0) else (b.medicine.unit_price or Decimal("0.00"))
            val_at_risk = (unit_ret * Decimal(b.quantity_available)).quantize(Decimal("0.01"))
            expiry_risk_value += val_at_risk
            expiry_risk_report.append({
                "id": b.id,
                "medicine_id": b.medicine_id,
                "medicine_name": b.medicine.brand_name,
                "sku": b.medicine.sku,
                "batch_number": b.batch_number,
                "expiry_date": b.expiry_date.isoformat(),
                "days_left": (b.expiry_date - today).days,
                "quantity_available": int(b.quantity_available),
                "retail_price": float(unit_ret),
                "value_at_risk": float(val_at_risk),
            })

        sales_by_category = sorted(
            [
                {
                    "category": v["category"],
                    "label": v["label"],
                    "units_sold": v["units_sold"],
                    "revenue": float(v["revenue"].quantize(Decimal("0.01"))),
                }
                for v in cat_agg.values()
            ],
            key=lambda x: (-x["revenue"], -x["units_sold"]),
        )
        sales_by_source = [
            {
                "source": v["source"],
                "label": v["label"],
                "orders": v["orders"],
                "revenue": float(v["revenue"].quantize(Decimal("0.01"))),
            }
            for v in src_agg.values()
        ]
        top_selling_medicines = sorted(
            [
                {
                    "medicine_id": v["medicine_id"],
                    "medicine_name": v["medicine_name"],
                    "category": v["category"],
                    "quantity_sold": v["quantity_sold"],
                    "revenue": float(v["revenue"].quantize(Decimal("0.01"))),
                }
                for v in med_agg.values()
            ],
            key=lambda x: (-x["revenue"], -x["quantity_sold"]),
        )[:10]

        return Response({
            "period": period,
            "start_date": start_date.isoformat(),
            "end_date": today.isoformat(),
            "financial_summary": {
                "gross_revenue": float(gross_revenue.quantize(Decimal("0.01"))),
                "estimated_cogs": float(estimated_cogs.quantize(Decimal("0.01"))),
                "estimated_profit": float(estimated_profit.quantize(Decimal("0.01"))),
                "average_order_value": float(avg_order_value.quantize(Decimal("0.01"))),
                "total_orders": total_orders,
                "expiry_risk_value": float(expiry_risk_value.quantize(Decimal("0.01"))),
                "paid_vs_unpaid": {
                    "paid_orders": paid_orders,
                    "paid_revenue": float(paid_revenue.quantize(Decimal("0.01"))),
                    "unpaid_orders": unpaid_orders,
                    "unpaid_revenue": float(unpaid_revenue.quantize(Decimal("0.01"))),
                },
            },
            "sales_by_category": sales_by_category,
            "sales_by_source": sales_by_source,
            "top_selling_medicines": top_selling_medicines,
            "expiry_risk_report": expiry_risk_report,
        }, status=200)
