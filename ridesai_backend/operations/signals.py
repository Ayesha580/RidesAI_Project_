"""
Signals for Operations App.
Handles non-blocking zero-click auto-printing of receipts (KOT and Customer Invoice)
upon order creation and confirmation.
"""

import logging
from django.db.models.signals import post_save, pre_save
from django.dispatch import receiver

from .models import Order
from .printing.printer_service import trigger_auto_print_for_order
from .services.dispatch_service import assign_best_rider

logger = logging.getLogger("operations.signals")


@receiver(pre_save, sender=Order)
def order_pre_save_track_status(sender, instance, **kwargs):
    """Caches previous order status before saving to detect status transitions."""
    if kwargs.get("raw"):
        return
    if instance.pk:
        try:
            old = Order.objects.get(pk=instance.pk)
            instance._previous_status = old.status
        except Order.DoesNotExist:
            instance._previous_status = None
    else:
        instance._previous_status = None


@receiver(post_save, sender=Order)
def order_auto_assign_rider_on_save(sender, instance, created, **kwargs):
    """
    Auto-assigns the best available delivery rider when an order status
    transitions to 'prepared' (or 'ready') if not already assigned.
    """
    if kwargs.get("raw"):
        return
    prev_status = getattr(instance, "_previous_status", None)
    is_prepared_status = instance.status in (Order.STATUS_PREPARED, Order.STATUS_READY)

    # Trigger when transitioning from preparing to prepared, or when marked prepared without a rider
    if is_prepared_status and not instance.assigned_rider:
        company = getattr(instance, "company", None)
        if company and not getattr(company, "auto_dispatch_enabled", True):
            return
        if prev_status == Order.STATUS_PREPARING or not prev_status or not instance.assigned_rider:
            try:
                assign_best_rider(instance)
            except Exception as exc:
                logger.error(
                    f"[Auto-Assign Signal Error] Failed to auto-assign rider for Order #{instance.order_number}: {exc}",
                    exc_info=True,
                )


@receiver(post_save, sender=Order)
def order_auto_print_on_save(sender, instance, created, **kwargs):
    """
    Non-blocking auto-print hook on Order save.
    Fires ONLY when:
    1. created is True (new order placed by AI agent or dashboard), OR
    2. Order status is 'confirmed' and zero prior print logs exist for this order
       (prevents duplicate prints on subsequent status updates).
    """
    if kwargs.get("raw"):
        return
    company = getattr(instance, "company", None)
    if not company:
        return

    # Check if either auto-print setting is enabled for this company
    auto_kot = getattr(company, "auto_print_kot", False)
    auto_invoice = getattr(company, "auto_print_invoice", False)
    if not (auto_kot or auto_invoice):
        return

    should_print = False
    if created:
        should_print = True
    elif instance.status == "confirmed" and not instance.print_logs.exists():
        should_print = True

    if should_print:
        try:
            trigger_auto_print_for_order(instance)
        except Exception as exc:
            logger.error(
                f"[Auto-Print Signal Error] Failed to trigger auto-print for Order #{instance.order_number}: {exc}",
                exc_info=True,
            )


# ============================================================================
# Live Integrations Sync Signals (Google Sheets & Multi-Department Webhooks)
# ============================================================================

from django.db import transaction
from .integrations_service import enqueue_integration_dispatch, has_active_integrations
from .models import (
    Appointment,
    ClinicAppointment,
    ClinicPatient,
    Customer,
    DispatchTicket,
    GroceryCustomer,
    GroceryOrder,
    HospitalAppointment,
    HospitalPatient,
    Patient,
    PharmacyCustomer,
    PharmacyOrder,
    RestaurantGuestProfile,
    RetailCustomer,
    RetailOrder,
)


def _schedule_vertical_sync(company_id, event_type, department, payload_builder):
    """
    Guards vertical saves with zero overhead when the tenant has no active integrations.
    Executes payload extraction + thread dispatch strictly after transaction commit.
    """
    if not company_id or not has_active_integrations(company_id):
        return

    def _on_commit():
        try:
            payload = payload_builder()
            if payload:
                enqueue_integration_dispatch(company_id, event_type, department, payload)
        except Exception as exc:
            logger.warning(f"[Integration Signal Error] event={event_type}: {exc}", exc_info=True)

    transaction.on_commit(_on_commit)


def _iso(dt):
    return dt.isoformat() if dt else ""


@receiver(post_save, sender=Order)
def sync_restaurant_order_to_integrations(sender, instance, created, **kwargs):
    if kwargs.get("raw") or not instance.company_id:
        return
    evt = "order.created" if created else "order.updated"
    order_id = instance.id
    btype = (getattr(instance.company, "business_type", "") or "restaurant").strip().lower() or "restaurant"
    dept = "restaurant" if "rest" in btype or btype == "restaurant" else btype

    def _build():
        fresh = Order.objects.filter(pk=order_id).prefetch_related("items").first()
        if not fresh:
            return None
        items_txt = ", ".join(
            f"{float(it.quantity):g}x {it.item_name}" for it in fresh.items.all()
        )
        return {
            "record_key": f"order:{fresh.id}",
            "vertical": btype,
            "department": dept,
            "order_code": fresh.order_number,
            "customer_name": fresh.customer_name,
            "customer_phone": fresh.customer_phone,
            "status": fresh.status,
            "items_summary": items_txt or fresh.order_type,
            "total_amount": float(fresh.total or 0),
            "notes": fresh.notes or "",
            "updated_at": _iso(fresh.updated_at),
        }

    _schedule_vertical_sync(instance.company_id, evt, dept, _build)


@receiver(post_save, sender=HospitalAppointment)
def sync_hospital_appointment_to_integrations(sender, instance, created, **kwargs):
    if kwargs.get("raw") or not instance.company_id:
        return
    evt = "order.created" if created else "order.updated"
    appt_id = instance.id

    def _build():
        fresh = HospitalAppointment.objects.filter(pk=appt_id).select_related("doctor", "department").first()
        if not fresh:
            return None
        doc_name = fresh.doctor.full_name if fresh.doctor else "Doctor"
        t_str = fresh.appointment_time.strftime("%H:%M") if fresh.appointment_time else ""
        return {
            "record_key": f"hosp_appt:{fresh.id}",
            "vertical": "hospital",
            "department": "hospital",
            "order_code": f"OPD-T{fresh.token_number}",
            "customer_name": fresh.patient_name,
            "customer_phone": fresh.patient_phone,
            "status": fresh.status,
            "items_summary": f"OPD: {doc_name} ({fresh.appointment_date} {t_str})".strip(),
            "total_amount": float(fresh.consultation_fee or 0),
            "notes": fresh.chief_complaint or fresh.notes or "",
            "updated_at": _iso(fresh.updated_at),
        }

    _schedule_vertical_sync(instance.company_id, evt, "hospital", _build)


@receiver(post_save, sender=Appointment)
def sync_legacy_appointment_to_integrations(sender, instance, created, **kwargs):
    if kwargs.get("raw") or not instance.company_id:
        return
    evt = "order.created" if created else "order.updated"
    appt_id = instance.id
    dept = (getattr(instance.company, "business_type", "") or "hospital").strip().lower() or "hospital"

    def _build():
        fresh = Appointment.objects.filter(pk=appt_id).select_related("doctor").first()
        if not fresh:
            return None
        doc_name = fresh.doctor.name if fresh.doctor else "Doctor"
        return {
            "record_key": f"appt:{fresh.id}",
            "vertical": dept,
            "department": dept,
            "order_code": fresh.appointment_number,
            "customer_name": fresh.patient_name,
            "customer_phone": fresh.patient_phone,
            "status": fresh.status,
            "items_summary": f"Appointment: {doc_name} ({fresh.appointment_date or ''} {fresh.appointment_time or ''})".strip(),
            "total_amount": 0.0,
            "notes": fresh.reason or fresh.staff_notes or "",
            "updated_at": _iso(fresh.updated_at),
        }

    _schedule_vertical_sync(instance.company_id, evt, dept, _build)


@receiver(post_save, sender=PharmacyOrder)
def sync_pharmacy_order_to_integrations(sender, instance, created, **kwargs):
    if kwargs.get("raw") or not instance.company_id:
        return
    evt = "order.created" if created else "order.updated"
    order_id = instance.id

    def _build():
        fresh = PharmacyOrder.objects.filter(pk=order_id).prefetch_related("items").first()
        if not fresh:
            return None
        items_txt = ", ".join(
            f"{int(it.quantity)}x {it.medicine_name}" for it in fresh.items.all()
        )
        return {
            "record_key": f"pharm_order:{fresh.id}",
            "vertical": "pharmacy",
            "department": "pharmacy",
            "order_code": fresh.order_number,
            "customer_name": fresh.customer_name,
            "customer_phone": fresh.customer_phone,
            "status": fresh.status,
            "items_summary": items_txt or fresh.order_type,
            "total_amount": float(fresh.total_amount or 0),
            "notes": fresh.notes or "",
            "updated_at": _iso(fresh.updated_at),
        }

    _schedule_vertical_sync(instance.company_id, evt, "pharmacy", _build)


@receiver(post_save, sender=ClinicAppointment)
def sync_clinic_appointment_to_integrations(sender, instance, created, **kwargs):
    if kwargs.get("raw") or not instance.company_id:
        return
    evt = "order.created" if created else "order.updated"
    appt_id = instance.id

    def _build():
        fresh = ClinicAppointment.objects.filter(pk=appt_id).select_related("doctor", "service").first()
        if not fresh:
            return None
        doc_name = fresh.doctor.full_name if fresh.doctor else "Doctor"
        svc_name = fresh.service.name if fresh.service else "Consultation"
        t_str = fresh.appointment_time.strftime("%H:%M") if fresh.appointment_time else ""
        return {
            "record_key": f"clinic_appt:{fresh.id}",
            "vertical": "clinic",
            "department": "clinic",
            "order_code": f"CLN-T{fresh.token_number}",
            "customer_name": fresh.patient_name,
            "customer_phone": fresh.patient_phone,
            "status": fresh.status,
            "items_summary": f"{svc_name} — {doc_name} ({fresh.appointment_date} {t_str})".strip(),
            "total_amount": float(fresh.fee or 0),
            "notes": fresh.notes or "",
            "updated_at": _iso(fresh.updated_at),
        }

    _schedule_vertical_sync(instance.company_id, evt, "clinic", _build)


@receiver(post_save, sender=RetailOrder)
def sync_retail_order_to_integrations(sender, instance, created, **kwargs):
    if kwargs.get("raw") or not instance.company_id:
        return
    evt = "order.created" if created else "order.updated"
    order_id = instance.id

    def _build():
        fresh = RetailOrder.objects.filter(pk=order_id).prefetch_related("items").first()
        if not fresh:
            return None
        items_txt = ", ".join(
            f"{int(it.quantity)}x {it.item_title}" + (f" ({it.variant_label})" if it.variant_label else "")
            for it in fresh.items.all()
        )
        return {
            "record_key": f"retail_order:{fresh.id}",
            "vertical": "retail",
            "department": "retail",
            "order_code": fresh.order_number,
            "customer_name": fresh.customer_name,
            "customer_phone": fresh.customer_phone,
            "status": fresh.status,
            "items_summary": items_txt or fresh.order_type,
            "total_amount": float(fresh.total_amount or 0),
            "notes": fresh.notes or "",
            "updated_at": _iso(fresh.updated_at),
        }

    _schedule_vertical_sync(instance.company_id, evt, "retail", _build)


@receiver(post_save, sender=GroceryOrder)
def sync_grocery_order_to_integrations(sender, instance, created, **kwargs):
    if kwargs.get("raw") or not instance.company_id:
        return
    evt = "order.created" if created else "order.updated"
    order_id = instance.id

    def _build():
        fresh = GroceryOrder.objects.filter(pk=order_id).prefetch_related("items").first()
        if not fresh:
            return None
        items_txt = ", ".join(
            f"{float(it.quantity):g} {it.unit} {it.item_name}" for it in fresh.items.all()
        )
        return {
            "record_key": f"grocery_order:{fresh.id}",
            "vertical": "grocery",
            "department": "grocery",
            "order_code": fresh.order_number,
            "customer_name": fresh.customer_name,
            "customer_phone": fresh.customer_phone,
            "status": fresh.status,
            "items_summary": items_txt or fresh.order_type,
            "total_amount": float(fresh.total_amount or 0),
            "notes": fresh.notes or "",
            "updated_at": _iso(fresh.updated_at),
        }

    _schedule_vertical_sync(instance.company_id, evt, "grocery", _build)


# --- Customer / Patient Upsert Signals Across All 6 Verticals ---


@receiver(post_save, sender=Customer)
def sync_core_customer_to_integrations(sender, instance, **kwargs):
    if kwargs.get("raw") or not instance.company_id:
        return
    btype = (getattr(instance.company, "business_type", "") or "restaurant").strip().lower() or "restaurant"
    cid = instance.id

    def _build():
        fresh = Customer.objects.filter(pk=cid).first()
        if not fresh:
            return None
        return {
            "record_key": f"customer:{fresh.id}",
            "vertical": btype,
            "name": fresh.name or fresh.phone,
            "phone": fresh.phone,
            "email": "",
            "notes": fresh.delivery_address or "",
            "updated_at": _iso(fresh.updated_at),
        }

    _schedule_vertical_sync(instance.company_id, "customer.upserted", btype, _build)


@receiver(post_save, sender=RestaurantGuestProfile)
def sync_restaurant_guest_to_integrations(sender, instance, **kwargs):
    if kwargs.get("raw") or not instance.company_id:
        return
    gid = instance.id

    def _build():
        fresh = RestaurantGuestProfile.objects.filter(pk=gid).first()
        if not fresh:
            return None
        return {
            "record_key": f"rest_guest:{fresh.id}",
            "vertical": "restaurant",
            "name": fresh.name or fresh.display_phone or fresh.phone,
            "phone": fresh.display_phone or fresh.phone,
            "email": "",
            "notes": fresh.dietary_notes or "",
            "updated_at": _iso(fresh.updated_at),
        }

    _schedule_vertical_sync(instance.company_id, "customer.upserted", "restaurant", _build)


@receiver(post_save, sender=HospitalPatient)
def sync_hospital_patient_to_integrations(sender, instance, **kwargs):
    if kwargs.get("raw") or not instance.company_id:
        return
    pid = instance.id

    def _build():
        fresh = HospitalPatient.objects.filter(pk=pid).first()
        if not fresh:
            return None
        return {
            "record_key": f"hosp_patient:{fresh.id}",
            "vertical": "hospital",
            "name": fresh.full_name,
            "phone": fresh.phone,
            "email": "",
            "notes": f"MRN: {fresh.mrn}" + (f" | Allergies: {fresh.allergies}" if fresh.allergies else ""),
            "updated_at": _iso(fresh.updated_at),
        }

    _schedule_vertical_sync(instance.company_id, "customer.upserted", "hospital", _build)


@receiver(post_save, sender=Patient)
def sync_legacy_patient_to_integrations(sender, instance, **kwargs):
    if kwargs.get("raw") or not instance.company_id:
        return
    pid = instance.id

    def _build():
        fresh = Patient.objects.filter(pk=pid).first()
        if not fresh:
            return None
        return {
            "record_key": f"patient:{fresh.id}",
            "vertical": "hospital",
            "name": fresh.name,
            "phone": fresh.phone,
            "email": "",
            "notes": fresh.notes or "",
            "updated_at": _iso(fresh.updated_at),
        }

    _schedule_vertical_sync(instance.company_id, "customer.upserted", "hospital", _build)


@receiver(post_save, sender=PharmacyCustomer)
def sync_pharmacy_customer_to_integrations(sender, instance, **kwargs):
    if kwargs.get("raw") or not instance.company_id:
        return
    cid = instance.id

    def _build():
        fresh = PharmacyCustomer.objects.filter(pk=cid).first()
        if not fresh:
            return None
        return {
            "record_key": f"pharm_customer:{fresh.id}",
            "vertical": "pharmacy",
            "name": fresh.full_name,
            "phone": fresh.phone,
            "email": fresh.email or "",
            "notes": fresh.allergies or fresh.address or "",
            "updated_at": _iso(fresh.updated_at),
        }

    _schedule_vertical_sync(instance.company_id, "customer.upserted", "pharmacy", _build)


@receiver(post_save, sender=ClinicPatient)
def sync_clinic_patient_to_integrations(sender, instance, **kwargs):
    if kwargs.get("raw") or not instance.company_id:
        return
    pid = instance.id

    def _build():
        fresh = ClinicPatient.objects.filter(pk=pid).first()
        if not fresh:
            return None
        return {
            "record_key": f"clinic_patient:{fresh.id}",
            "vertical": "clinic",
            "name": fresh.full_name,
            "phone": fresh.phone,
            "email": "",
            "notes": f"Code: {fresh.patient_code}" + (f" | Allergies: {fresh.allergies}" if fresh.allergies else ""),
            "updated_at": _iso(fresh.updated_at),
        }

    _schedule_vertical_sync(instance.company_id, "customer.upserted", "clinic", _build)


@receiver(post_save, sender=RetailCustomer)
def sync_retail_customer_to_integrations(sender, instance, **kwargs):
    if kwargs.get("raw") or not instance.company_id:
        return
    cid = instance.id

    def _build():
        fresh = RetailCustomer.objects.filter(pk=cid).first()
        if not fresh:
            return None
        return {
            "record_key": f"retail_customer:{fresh.id}",
            "vertical": "retail",
            "name": fresh.full_name,
            "phone": fresh.phone,
            "email": fresh.email or "",
            "notes": f"Code: {fresh.customer_code}" + (f" | {fresh.notes}" if fresh.notes else ""),
            "updated_at": _iso(fresh.updated_at),
        }

    _schedule_vertical_sync(instance.company_id, "customer.upserted", "retail", _build)


@receiver(post_save, sender=GroceryCustomer)
def sync_grocery_customer_to_integrations(sender, instance, **kwargs):
    if kwargs.get("raw") or not instance.company_id:
        return
    cid = instance.id

    def _build():
        fresh = GroceryCustomer.objects.filter(pk=cid).first()
        if not fresh:
            return None
        return {
            "record_key": f"grocery_customer:{fresh.id}",
            "vertical": "grocery",
            "name": fresh.full_name,
            "phone": fresh.phone,
            "email": "",
            "notes": f"Code: {fresh.customer_code}" + (f" | {fresh.delivery_address}" if fresh.delivery_address else ""),
            "updated_at": _iso(fresh.updated_at),
        }

    _schedule_vertical_sync(instance.company_id, "customer.upserted", "grocery", _build)


@receiver(post_save, sender=DispatchTicket)
def sync_dispatch_ticket_to_integrations(sender, instance, created, **kwargs):
    if kwargs.get("raw") or not instance.company_id:
        return
    evt = "order.created" if created else "order.updated"
    tid = instance.id
    dept = (instance.target_department or "dispatch").strip().lower() or "dispatch"

    def _build():
        fresh = (
            DispatchTicket.objects.filter(pk=tid)
            .select_related("order")
            .first()
        )
        if not fresh:
            return None
        total_amt = float(fresh.order.total or 0) if fresh.order else "—"
        src = fresh.source_department or "counter"
        tgt = fresh.target_department or "dispatch"
        summary = fresh.items_summary or f"Dispatch {src.title()} -> {tgt.title()}"
        note_parts = [f"Route: {src} -> {tgt}", f"Priority: {fresh.priority}"]
        if fresh.reference_code:
            note_parts.append(f"Ref: {fresh.reference_code}")
        if fresh.notes:
            note_parts.append(fresh.notes)
        return {
            "record_key": f"dispatch:{fresh.id}",
            "vertical": "dispatch",
            "department": tgt,
            "order_code": fresh.ticket_code,
            "customer_name": fresh.customer_name or "Walk-in Customer",
            "customer_phone": fresh.customer_phone or "",
            "status": fresh.status,
            "items_summary": summary,
            "total_amount": total_amt,
            "notes": " | ".join(note_parts),
            "updated_at": _iso(fresh.updated_at),
        }

    _schedule_vertical_sync(instance.company_id, evt, dept, _build)


