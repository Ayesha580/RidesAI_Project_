import os
import re
import secrets
import uuid
from decimal import Decimal
from django.conf import settings
from django.db import models
from django.utils import timezone


class Order(models.Model):
    STATUS_NEW = "new"
    STATUS_PENDING = "pending"
    STATUS_CONFIRMED = "confirmed"
    STATUS_PREPARING = "preparing"
    STATUS_PREPARED = "prepared"
    STATUS_READY = "ready"
    STATUS_ASSIGNED = "assigned"
    STATUS_PICKED_UP = "picked_up"
    STATUS_ON_THE_WAY = "on_the_way"
    STATUS_OUT_FOR_DELIVERY = "out_for_delivery"
    STATUS_DELIVERED = "delivered"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [(x, x.replace("_", " ").title()) for x in (
        STATUS_NEW, STATUS_PENDING, STATUS_CONFIRMED, STATUS_PREPARING,
        STATUS_PREPARED, STATUS_READY, STATUS_ASSIGNED, STATUS_PICKED_UP,
        STATUS_ON_THE_WAY, STATUS_OUT_FOR_DELIVERY, STATUS_DELIVERED, STATUS_CANCELLED,
    )]

    ORDER_TYPE_DELIVERY = "delivery"
    ORDER_TYPE_DINE_IN = "dine_in"
    ORDER_TYPE_TAKEAWAY = "takeaway"
    ORDER_TYPE_CHOICES = [
        (ORDER_TYPE_DELIVERY, "Delivery"),
        (ORDER_TYPE_DINE_IN, "Dine-In"),
        (ORDER_TYPE_TAKEAWAY, "Takeaway"),
    ]

    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE, related_name="orders")
    order_number = models.CharField(max_length=24, unique=True, editable=False)
    order_type = models.CharField(max_length=20, choices=ORDER_TYPE_CHOICES, default=ORDER_TYPE_DELIVERY, db_index=True)
    table_number = models.CharField(max_length=40, blank=True, default="")
    table = models.ForeignKey(
        "operations.RestaurantTable",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="orders",
    )
    customer_name = models.CharField(max_length=160)
    customer_email = models.EmailField(blank=True)
    customer_phone = models.CharField(max_length=40, blank=True)
    delivery_address = models.TextField(blank=True)
    delivery_lat = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    delivery_lng = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_NEW, db_index=True)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    delivery_fee = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    notes = models.TextField(blank=True)
    source = models.CharField(max_length=20, default="dashboard", choices=[("dashboard", "Dashboard"), ("agent", "AI Agent"), ("api", "API")])
    prep_started_at = models.DateTimeField(null=True, blank=True)
    ready_at = models.DateTimeField(null=True, blank=True)
    dispatched_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    cod_collected = models.BooleanField(default=False)
    cod_settled = models.BooleanField(default=False)
    cod_settled_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="created_orders")
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="assigned_business_orders")
    assigned_rider = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assigned_deliveries",
    )
    assigned_team = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [models.Index(fields=["company", "status", "-created_at"], name="op_order_comp_status_idx")]

    def save(self, *args, **kwargs):
        if not self.order_number:
            self.order_number = f"RA-{timezone.now():%y%m%d}-{uuid.uuid4().hex[:8].upper()}"
        super().save(*args, **kwargs)

    def __str__(self):
        return self.order_number


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    item = models.ForeignKey("companies.CatalogItem", null=True, blank=True, on_delete=models.SET_NULL)
    item_name = models.CharField(max_length=200)
    quantity = models.DecimalField(max_digits=12, decimal_places=3, default=1)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2)
    line_total = models.DecimalField(max_digits=12, decimal_places=2)
    selected_modifiers = models.JSONField(default=list, blank=True)
    item_notes = models.TextField(blank=True, default="")


class DeliveryAssignment(models.Model):
    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE, related_name="delivery_assignments")
    order = models.OneToOneField(Order, on_delete=models.CASCADE, related_name="delivery")
    rider = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="delivery_assignments")
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="dispatched_deliveries")
    status = models.CharField(max_length=20, choices=Order.STATUS_CHOICES, default=Order.STATUS_ASSIGNED)
    assigned_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class OrderEvent(models.Model):
    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE, related_name="order_events")
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="events")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    event_type = models.CharField(max_length=60)
    from_status = models.CharField(max_length=20, blank=True)
    to_status = models.CharField(max_length=20, blank=True)
    note = models.TextField(blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Customer(models.Model):
    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE, related_name="customers")
    phone = models.CharField(max_length=40, db_index=True)
    name = models.CharField(max_length=160, blank=True)
    delivery_address = models.TextField(blank=True, default="")
    daily_voice_count = models.IntegerField(default=0)
    last_voice_date = models.DateField(null=True, blank=True)
    daily_text_count = models.IntegerField(default=0)
    last_text_date = models.DateField(null=True, blank=True)
    daily_call_count = models.IntegerField(default=0)
    last_call_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("company", "phone")
        indexes = [
            models.Index(fields=["company", "phone"], name="op_cust_comp_phone_idx"),
        ]

    def __str__(self):
        return f"{self.name or self.phone} ({self.company.name})"


class AgentConversation(models.Model):
    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE, related_name="agent_conversations")
    conversation_key = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    customer_name = models.CharField(max_length=160, blank=True)
    customer_email = models.EmailField(blank=True)
    customer_phone = models.CharField(max_length=40, blank=True)
    daily_voice_count = models.IntegerField(default=0)
    last_voice_date = models.DateField(null=True, blank=True)
    daily_text_count = models.IntegerField(default=0)
    last_text_date = models.DateField(null=True, blank=True)
    daily_call_count = models.IntegerField(default=0)
    last_call_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=[("bot", "Bot"), ("human", "Human handover"), ("closed", "Closed")], default="bot")
    assigned_to = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="agent_handover_conversations")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class AgentMessage(models.Model):
    conversation = models.ForeignKey(AgentConversation, on_delete=models.CASCADE, related_name="messages")
    role = models.CharField(max_length=20, choices=[("user", "User"), ("assistant", "Assistant"), ("system", "System"), ("human", "Human")])
    content = models.TextField()
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")


class AgentActionLog(models.Model):
    company = models.ForeignKey("companies.Company", on_delete=models.CASCADE, related_name="agent_action_logs")
    conversation = models.ForeignKey(AgentConversation, null=True, blank=True, on_delete=models.SET_NULL)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    action = models.CharField(max_length=80)
    allowed = models.BooleanField(default=False)
    request_data = models.JSONField(default=dict, blank=True)
    result_data = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


# ============================================================================
# Phase 2: WhatsApp Live Calling Models
# ============================================================================

class VoiceCall(models.Model):
    DIRECTION_CHOICES = [
        ("inbound", "Inbound"),
        ("outbound", "Outbound"),
    ]
    STATUS_CHOICES = [
        ("initiated", "Initiated"),
        ("ringing", "Ringing"),
        ("accepted", "Accepted"),
        ("rejected", "Rejected"),
        ("terminated", "Terminated"),
        ("failed", "Failed"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="voice_calls",
    )
    call_id = models.CharField(max_length=128, unique=True, db_index=True)
    customer_phone = models.CharField(max_length=32, db_index=True)
    direction = models.CharField(max_length=16, choices=DIRECTION_CHOICES, default="inbound")
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default="initiated")
    sdp_offer = models.TextField(blank=True, default="")
    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    duration_seconds = models.PositiveIntegerField(default=0)
    error_code = models.CharField(max_length=32, blank=True, default="")
    error_message = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=["company", "status", "-created_at"], name="op_call_comp_status_idx"),
            models.Index(fields=["customer_phone", "-created_at"], name="op_call_phone_idx"),
        ]

    def __str__(self):
        return f"Call {self.call_id} ({self.status}) - {self.customer_phone}"


class CallPermission(models.Model):
    PERMISSION_TYPE_CHOICES = [
        ("template_request", "Template Request"),
        ("profile_opt_in", "Profile Opt-In"),
        ("inbound_call", "Inbound Call"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="call_permissions",
    )
    customer_phone = models.CharField(max_length=32, db_index=True)
    permission_type = models.CharField(
        max_length=32,
        choices=PERMISSION_TYPE_CHOICES,
        default="template_request",
    )
    is_granted = models.BooleanField(default=False)
    granted_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = ("company", "customer_phone")
        ordering = ("-created_at",)

    def __str__(self):
        status_text = "Granted" if self.is_granted else "Denied"
        return f"CallPermission {self.customer_phone} ({status_text}) - {self.company.name}"


class CallEvent(models.Model):
    call = models.ForeignKey(VoiceCall, on_delete=models.CASCADE, related_name="events")
    event_type = models.CharField(max_length=64)
    raw_payload = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("created_at", "id")

    def __str__(self):
        return f"CallEvent {self.event_type} on {self.call.call_id} @ {self.created_at}"


class OrderPrintLog(models.Model):
    SLIP_INVOICE = "invoice"
    SLIP_KOT = "kot"
    SLIP_CHOICES = [
        (SLIP_INVOICE, "Customer Invoice"),
        (SLIP_KOT, "Kitchen Order Ticket"),
    ]

    MODE_BROWSER = "browser"
    MODE_ESCPOS_LOCAL = "escpos_local"
    MODE_CHOICES = [
        (MODE_BROWSER, "Browser Print"),
        (MODE_ESCPOS_LOCAL, "Local ESC/POS Spooler"),
    ]

    STATUS_SUCCESS = "success"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = [
        (STATUS_SUCCESS, "Success"),
        (STATUS_FAILED, "Failed"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="order_print_logs",
    )
    order = models.ForeignKey(
        Order,
        on_delete=models.CASCADE,
        related_name="print_logs",
    )
    slip_type = models.CharField(max_length=20, choices=SLIP_CHOICES, default=SLIP_INVOICE)
    print_mode = models.CharField(max_length=20, choices=MODE_CHOICES, default=MODE_BROWSER)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_SUCCESS)
    error_message = models.TextField(blank=True, default="")
    printed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="order_prints",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)

    def __str__(self):
        return f"PrintLog #{self.order.order_number} [{self.slip_type.upper()}] ({self.status})"


class MedicineBatch(models.Model):
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="medicine_batches",
        db_index=True,
    )
    item = models.ForeignKey(
        "companies.CatalogItem",
        on_delete=models.CASCADE,
        related_name="medicine_batches",
    )
    batch_number = models.CharField(max_length=100)
    expiry_date = models.DateField()
    quantity = models.PositiveIntegerField(default=0)
    supplier_name = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("expiry_date",)
        indexes = [
            models.Index(fields=["company", "expiry_date"]),
            models.Index(fields=["company", "batch_number"]),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "item", "batch_number"],
                name="unique_pharmacy_batch_per_item",
            )
        ]

    @property
    def status(self) -> str:
        from datetime import date, timedelta
        today = date.today()
        if self.expiry_date < today:
            return "expired"
        elif self.expiry_date <= today + timedelta(days=30):
            return "expiring_soon"
        return "safe"

    def __str__(self):
        return f"Batch {self.batch_number} - {self.item.name} ({self.status})"


class Prescription(models.Model):
    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_DISPENSED = "dispensed"

    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending Review"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_REJECTED, "Rejected"),
        (STATUS_DISPENSED, "Dispensed"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="prescriptions",
        db_index=True,
    )
    prescription_number = models.CharField(max_length=32, unique=True, editable=False)
    customer_name = models.CharField(max_length=255, blank=True, default="")
    customer_phone = models.CharField(max_length=32, db_index=True)
    requested_items_text = models.TextField(blank=True, default="")
    prescription_image_url = models.TextField(blank=True, default="")
    notes = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        db_index=True,
    )
    pharmacist_notes = models.TextField(blank=True, default="")
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reviewed_prescriptions",
    )
    linked_order = models.ForeignKey(
        Order,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="prescriptions",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=["company", "status", "-created_at"]),
        ]

    def save(self, *args, **kwargs):
        if not self.prescription_number:
            self.prescription_number = f"RX-{timezone.now():%y%m%d}-{uuid.uuid4().hex[:6].upper()}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.prescription_number} ({self.customer_phone}) - {self.status}"


# ============================================================================
# Phase 3: Clinic & Hospital Models
# ============================================================================

class Doctor(models.Model):
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="doctors",
        db_index=True,
    )
    name = models.CharField(max_length=255)
    specialty = models.CharField(max_length=150)
    qualification = models.CharField(max_length=255, blank=True, default="")
    consultation_fee = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    available_days = models.CharField(max_length=255, default="Mon-Sat")
    available_hours = models.CharField(max_length=150, default="10:00 AM - 06:00 PM")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)
        indexes = [
            models.Index(fields=["company", "is_active", "specialty"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.specialty})"


class Patient(models.Model):
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="patients",
        db_index=True,
    )
    name = models.CharField(max_length=255)
    phone = models.CharField(max_length=32, db_index=True)
    age = models.PositiveIntegerField(null=True, blank=True)
    gender = models.CharField(max_length=20, blank=True, default="")
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=["company", "phone"]),
        ]
        constraints = [
            models.UniqueConstraint(fields=["company", "phone"], name="unique_patient_phone_per_company")
        ]

    def __str__(self):
        return f"{self.name} ({self.phone})"


class Appointment(models.Model):
    STATUS_PENDING = "pending"
    STATUS_SCHEDULED = "scheduled"
    STATUS_CONFIRMED = "confirmed"
    STATUS_CHECKED_IN = "checked_in"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"
    STATUS_NO_SHOW = "no_show"

    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_SCHEDULED, "Scheduled"),
        (STATUS_CONFIRMED, "Confirmed"),
        (STATUS_CHECKED_IN, "Checked In"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_CANCELLED, "Cancelled"),
        (STATUS_NO_SHOW, "No Show"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="appointments",
        db_index=True,
    )
    appointment_number = models.CharField(max_length=32, unique=True, editable=False)
    doctor = models.ForeignKey(
        Doctor,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="appointments",
    )
    patient = models.ForeignKey(
        Patient,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="appointments",
    )
    patient_name = models.CharField(max_length=255)
    patient_phone = models.CharField(max_length=32, db_index=True)
    appointment_date = models.DateField(null=True, blank=True)
    appointment_time = models.CharField(max_length=50, blank=True, default="")
    reason = models.TextField(blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        db_index=True,
    )
    staff_notes = models.TextField(blank=True, default="")
    source = models.CharField(max_length=50, default="dashboard")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=["company", "status", "-created_at"]),
            models.Index(fields=["company", "appointment_date"]),
        ]

    def save(self, *args, **kwargs):
        if not self.appointment_number:
            self.appointment_number = f"APT-{timezone.now():%y%m%d}-{uuid.uuid4().hex[:6].upper()}"
        super().save(*args, **kwargs)

    def __str__(self):
        doc = self.doctor.name if self.doctor else "Unassigned"
        return f"{self.appointment_number} - {self.patient_name} with {doc} ({self.status})"


class ReturnRequest(models.Model):
    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_COMPLETED = "completed"

    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_REJECTED, "Rejected"),
        (STATUS_COMPLETED, "Completed"),
    ]

    TYPE_RETURN = "return"
    TYPE_EXCHANGE = "exchange"

    TYPE_CHOICES = [
        (TYPE_RETURN, "Return"),
        (TYPE_EXCHANGE, "Exchange"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="return_requests",
        db_index=True,
    )
    return_number = models.CharField(max_length=32, unique=True, editable=False)
    order = models.ForeignKey(
        Order,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="return_requests",
    )
    order_number = models.CharField(max_length=64, blank=True, default="")
    customer_name = models.CharField(max_length=255, blank=True, default="")
    customer_phone = models.CharField(max_length=32, db_index=True)
    item_summary = models.TextField(blank=True, default="")
    reason = models.TextField()
    request_type = models.CharField(
        max_length=20,
        choices=TYPE_CHOICES,
        default=TYPE_RETURN,
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        db_index=True,
    )
    staff_notes = models.TextField(blank=True, default="")
    replacement_order = models.ForeignKey(
        Order,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="exchange_requests",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=["company", "status", "-created_at"]),
            models.Index(fields=["company", "customer_phone"]),
        ]

    def save(self, *args, **kwargs):
        if not self.return_number:
            self.return_number = f"RET-{timezone.now():%y%m%d}-{uuid.uuid4().hex[:6].upper()}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.return_number} - {self.customer_name} ({self.request_type}: {self.status})"


# ============================================================================
# Hospital Vertical Models: Departments, Wards/Beds & Lab/Diagnostic Bookings
# ============================================================================

class HospitalDepartment(models.Model):
    WARD_OPD = "opd"
    WARD_EMERGENCY = "emergency"
    WARD_ICU = "icu"
    WARD_GENERAL = "general_ward"
    WARD_MATERNITY = "maternity"
    WARD_DIAGNOSTICS = "diagnostics"

    WARD_TYPE_CHOICES = [
        (WARD_OPD, "OPD"),
        (WARD_EMERGENCY, "Emergency"),
        (WARD_ICU, "ICU"),
        (WARD_GENERAL, "General Ward"),
        (WARD_MATERNITY, "Maternity"),
        (WARD_DIAGNOSTICS, "Lab / Diagnostics"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="hospital_departments",
        db_index=True,
    )
    name = models.CharField(max_length=150)
    code = models.CharField(max_length=24, blank=True, default="")
    ward_type = models.CharField(max_length=24, choices=WARD_TYPE_CHOICES, default=WARD_OPD)
    floor_or_location = models.CharField(max_length=120, blank=True, default="")
    total_beds = models.PositiveIntegerField(default=0)
    available_beds = models.PositiveIntegerField(default=0)
    is_24_7 = models.BooleanField(default=False)
    head_of_department = models.CharField(max_length=160, blank=True, default="")
    head_doctor = models.ForeignKey(
        Doctor,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="headed_departments",
    )
    phone_extension = models.CharField(max_length=32, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)
        indexes = [
            models.Index(fields=["company", "is_active", "ward_type"]),
        ]
        constraints = [
            models.UniqueConstraint(fields=["company", "name"], name="unique_hospital_department_per_company")
        ]

    def save(self, *args, **kwargs):
        if self.available_beds > self.total_beds:
            self.available_beds = self.total_beds
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} ({self.available_beds}/{self.total_beds} beds)"


class LabTestBooking(models.Model):
    STATUS_SCHEDULED = "scheduled"
    STATUS_CHECKED_IN = "checked_in"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"

    STATUS_CHOICES = [
        (STATUS_SCHEDULED, "Scheduled"),
        (STATUS_CHECKED_IN, "Checked In"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="lab_test_bookings",
        db_index=True,
    )
    booking_number = models.CharField(max_length=32, unique=True, editable=False)
    patient = models.ForeignKey(
        Patient,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="lab_bookings",
    )
    department = models.ForeignKey(
        HospitalDepartment,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="lab_bookings",
    )
    patient_name = models.CharField(max_length=255)
    patient_phone = models.CharField(max_length=32, db_index=True)
    test_name = models.CharField(max_length=255)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    scheduled_date = models.DateField(null=True, blank=True)
    scheduled_time = models.CharField(max_length=50, blank=True, default="")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_SCHEDULED, db_index=True)
    notes = models.TextField(blank=True, default="")
    source = models.CharField(max_length=20, default="dashboard")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=["company", "status", "-created_at"]),
            models.Index(fields=["company", "patient_phone"]),
        ]

    def save(self, *args, **kwargs):
        if not self.booking_number:
            self.booking_number = f"LAB-{timezone.now():%y%m%d}-{uuid.uuid4().hex[:6].upper()}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.booking_number} - {self.test_name} ({self.patient_name})"


# ============================================================================
# Owner-Editable Notification Templates & Per-Event Toggles (Multi-Tenant)
# ============================================================================

class NotificationTemplate(models.Model):
    EVENT_ORDER_CONFIRMED = "order_confirmed"
    EVENT_ORDER_PREPARING = "order_preparing"
    EVENT_OUT_FOR_DELIVERY = "out_for_delivery"
    EVENT_ORDER_DELIVERED = "order_delivered"
    EVENT_ORDER_CANCELLED = "order_cancelled"
    EVENT_APPOINTMENT_CONFIRMED = "appointment_confirmed"
    EVENT_APPOINTMENT_REMINDER = "appointment_reminder"
    EVENT_LAB_BOOKING_CONFIRMED = "lab_booking_confirmed"

    EVENT_TYPE_CHOICES = [
        (EVENT_ORDER_CONFIRMED, "Order Confirmed"),
        (EVENT_ORDER_PREPARING, "Order Preparing"),
        (EVENT_OUT_FOR_DELIVERY, "Out for Delivery"),
        (EVENT_ORDER_DELIVERED, "Order Delivered"),
        (EVENT_ORDER_CANCELLED, "Order Cancelled"),
        (EVENT_APPOINTMENT_CONFIRMED, "Appointment Confirmed"),
        (EVENT_APPOINTMENT_REMINDER, "Appointment Reminder"),
        (EVENT_LAB_BOOKING_CONFIRMED, "Lab Booking Confirmed"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="notification_templates",
        db_index=True,
    )
    event_type = models.CharField(max_length=40, choices=EVENT_TYPE_CHOICES, db_index=True)
    is_enabled = models.BooleanField(default=True)
    whatsapp_enabled = models.BooleanField(default=True)
    email_enabled = models.BooleanField(default=True)
    subject_template = models.CharField(max_length=255, blank=True, default="")
    body_template = models.TextField(blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("event_type",)
        constraints = [
            models.UniqueConstraint(
                fields=["company", "event_type"],
                name="unique_notification_template_per_company_event",
            )
        ]

    def __str__(self):
        return f"{self.company_id}:{self.event_type} (enabled={self.is_enabled})"


# ============================================================================
# Automated AI FAQ Suggestions & Continuous Learning Loop (Multi-Tenant)
# ============================================================================

class SuggestedFAQ(models.Model):
    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_DISMISSED = "dismissed"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_DISMISSED, "Dismissed"),
    ]

    CHANNEL_PUBLIC_WEB = "public_web"
    CHANNEL_WIDGET = "widget"
    CHANNEL_WHATSAPP = "whatsapp"
    CHANNEL_CHOICES = [
        (CHANNEL_PUBLIC_WEB, "Public Web"),
        (CHANNEL_WIDGET, "Website Widget"),
        (CHANNEL_WHATSAPP, "WhatsApp"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="suggested_faqs",
        db_index=True,
    )
    question = models.TextField()
    suggested_answer = models.TextField(blank=True, default="")
    source_channel = models.CharField(
        max_length=24,
        choices=CHANNEL_CHOICES,
        default=CHANNEL_PUBLIC_WEB,
    )
    occurrence_count = models.PositiveIntegerField(default=1)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        db_index=True,
    )
    approved_knowledge = models.ForeignKey(
        "companies.BusinessKnowledge",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="source_suggestions",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-occurrence_count", "-updated_at")
        indexes = [
            models.Index(fields=["company", "status", "-occurrence_count"]),
        ]

    def __str__(self):
        return f"[{self.company_id}] ({self.status} x{self.occurrence_count}) {self.question[:60]}"


# ============================================================================
# Restaurant Visual Floor-Plan Table Layout Model (Multi-Tenant)
# ============================================================================

class RestaurantTable(models.Model):
    STATUS_AVAILABLE = "available"
    STATUS_OCCUPIED = "occupied"
    STATUS_RESERVED = "reserved"
    STATUS_CLEANING = "cleaning"
    STATUS_CHOICES = [
        (STATUS_AVAILABLE, "Available"),
        (STATUS_OCCUPIED, "Occupied"),
        (STATUS_RESERVED, "Reserved"),
        (STATUS_CLEANING, "Cleaning"),
    ]

    SECTION_INDOOR = "indoor"
    SECTION_OUTDOOR = "outdoor"
    SECTION_VIP = "vip"
    SECTION_ROOFTOP = "rooftop"
    SECTION_CHOICES = [
        (SECTION_INDOOR, "Indoor"),
        (SECTION_OUTDOOR, "Outdoor"),
        (SECTION_VIP, "VIP"),
        (SECTION_ROOFTOP, "Rooftop"),
    ]

    SHAPE_ROUND = "round"
    SHAPE_SQUARE = "square"
    SHAPE_RECT = "rect"
    SHAPE_CHOICES = [
        (SHAPE_ROUND, "Round"),
        (SHAPE_SQUARE, "Square"),
        (SHAPE_RECT, "Rectangle"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="restaurant_tables",
        db_index=True,
    )
    table_number = models.CharField(max_length=40)
    capacity = models.PositiveIntegerField(default=4)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_AVAILABLE, db_index=True)
    section = models.CharField(max_length=32, choices=SECTION_CHOICES, default=SECTION_INDOOR, db_index=True)
    zone = models.CharField(max_length=60, default="Main Hall", db_index=True)
    shape = models.CharField(max_length=16, choices=SHAPE_CHOICES, default=SHAPE_SQUARE)
    pos_x = models.IntegerField(default=60)
    pos_y = models.IntegerField(default=60)
    guest_name = models.CharField(max_length=160, blank=True, default="")
    guest_phone = models.CharField(max_length=40, blank=True, default="")
    reservation_time = models.CharField(max_length=60, blank=True, default="")
    active_order = models.ForeignKey(
        Order,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assigned_tables",
    )
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("zone", "table_number")
        constraints = [
            models.UniqueConstraint(
                fields=["company", "table_number"],
                name="unique_restaurant_table_per_company",
            )
        ]

    def __str__(self):
        return f"{self.table_number} ({self.zone}) - {self.status}"


class TableReservation(models.Model):
    STATUS_PENDING = "pending"
    STATUS_CONFIRMED = "confirmed"
    STATUS_SEATED = "seated"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"
    STATUS_NO_SHOW = "no_show"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_CONFIRMED, "Confirmed"),
        (STATUS_SEATED, "Seated"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_CANCELLED, "Cancelled"),
        (STATUS_NO_SHOW, "No Show"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="table_reservations",
        db_index=True,
    )
    table = models.ForeignKey(
        RestaurantTable,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reservations",
    )
    customer_name = models.CharField(max_length=160)
    customer_phone = models.CharField(max_length=40, blank=True, default="")
    party_size = models.PositiveIntegerField(default=2)
    reservation_date = models.DateField(db_index=True)
    reservation_time = models.TimeField()
    reserved_at = models.DateTimeField(db_index=True)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_CONFIRMED,
        db_index=True,
    )
    special_requests = models.TextField(blank=True, default="")
    source = models.CharField(
        max_length=20,
        default="dashboard",
        choices=[("dashboard", "Dashboard"), ("agent", "AI Agent"), ("web", "Web")],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("reserved_at", "id")
        indexes = [
            models.Index(fields=["company", "reservation_date", "status"], name="op_res_comp_date_st_idx"),
            models.Index(fields=["company", "table", "reserved_at"], name="op_res_comp_tbl_dt_idx"),
        ]

    def __str__(self):
        tbl = self.table.table_number if self.table else "Unassigned"
        return f"{self.customer_name} ({self.party_size}p) @ {self.reservation_date} {self.reservation_time} [{tbl}]"


# ============================================================================
# Restaurant Ingredient Inventory, Dish Recipes & Stock Movement Logs
# ============================================================================

class RestaurantIngredient(models.Model):
    UNIT_CHOICES = [
        ("pcs", "Pieces (pcs)"),
        ("kg", "Kilograms (kg)"),
        ("g", "Grams (g)"),
        ("l", "Liters (l)"),
        ("ml", "Milliliters (ml)"),
        ("packs", "Packs"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="restaurant_ingredients",
        db_index=True,
    )
    name = models.CharField(max_length=160)
    sku = models.CharField(max_length=80, blank=True, default="")
    unit = models.CharField(max_length=16, choices=UNIT_CHOICES, default="pcs")
    current_stock = models.DecimalField(max_digits=12, decimal_places=3, default=Decimal("0"))
    low_stock_threshold = models.DecimalField(max_digits=12, decimal_places=3, default=Decimal("5"))
    cost_per_unit = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0"))
    supplier = models.ForeignKey(
        "operations.RestaurantSupplier",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="ingredients",
    )
    supplier_name = models.CharField(max_length=160, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(
                fields=["company", "name"],
                name="unique_rest_ingredient_per_company",
            )
        ]

    @property
    def stock_status(self) -> str:
        if self.current_stock <= 0:
            return "out_of_stock"
        if self.current_stock <= self.low_stock_threshold:
            return "low_stock"
        return "in_stock"

    def __str__(self):
        return f"{self.name} ({self.current_stock} {self.unit})"


class MenuItemRecipe(models.Model):
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="menu_item_recipes",
        db_index=True,
    )
    catalog_item = models.ForeignKey(
        "companies.CatalogItem",
        on_delete=models.CASCADE,
        related_name="recipe_ingredients",
    )
    ingredient = models.ForeignKey(
        RestaurantIngredient,
        on_delete=models.CASCADE,
        related_name="used_in_recipes",
    )
    quantity_required = models.DecimalField(max_digits=12, decimal_places=3, default=Decimal("1"))

    class Meta:
        ordering = ("ingredient__name",)
        constraints = [
            models.UniqueConstraint(
                fields=["catalog_item", "ingredient"],
                name="unique_recipe_ingredient_per_dish",
            )
        ]

    def __str__(self):
        return f"{self.catalog_item.name} -> {self.ingredient.name} ({self.quantity_required})"


class IngredientStockMovement(models.Model):
    MOVEMENT_ORDER_DEDUCTION = "order_deduction"
    MOVEMENT_ORDER_CANCEL_RESTORE = "order_cancellation_restore"
    MOVEMENT_RESTOCK = "restock"
    MOVEMENT_WASTE = "waste"
    MOVEMENT_MANUAL_ADJUSTMENT = "manual_adjustment"
    MOVEMENT_CHOICES = [
        (MOVEMENT_ORDER_DEDUCTION, "Order Deduction"),
        (MOVEMENT_ORDER_CANCEL_RESTORE, "Order Cancellation Restore"),
        (MOVEMENT_RESTOCK, "Restock"),
        (MOVEMENT_WASTE, "Waste / Spoilage"),
        (MOVEMENT_MANUAL_ADJUSTMENT, "Manual Adjustment"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="ingredient_stock_movements",
        db_index=True,
    )
    ingredient = models.ForeignKey(
        RestaurantIngredient,
        on_delete=models.CASCADE,
        related_name="movements",
    )
    movement_type = models.CharField(max_length=32, choices=MOVEMENT_CHOICES, db_index=True)
    quantity_delta = models.DecimalField(max_digits=12, decimal_places=3)
    stock_after = models.DecimalField(max_digits=12, decimal_places=3, default=Decimal("0"))
    reason = models.CharField(max_length=255, blank=True, default="")
    supplier = models.ForeignKey(
        "operations.RestaurantSupplier",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="stock_movements",
    )
    total_cost = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    order = models.ForeignKey(
        Order,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="ingredient_movements",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=["company", "ingredient", "-created_at"], name="op_ing_mov_comp_ing_idx"),
        ]

    def __str__(self):
        return f"{self.ingredient.name} {self.quantity_delta:+} ({self.movement_type})"


# ============================================================================
# Privacy, Data Retention & Customer Consent Ledger (PRD §12 — Multi-Tenant)
# ============================================================================

class DataRetentionPolicy(models.Model):
    company = models.OneToOneField(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="retention_policy",
    )
    chat_retention_days = models.PositiveIntegerField(default=90)
    order_pii_retention_days = models.PositiveIntegerField(default=365)
    auto_purge_enabled = models.BooleanField(default=False)
    last_purge_at = models.DateTimeField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"RetentionPolicy(company={self.company_id}, chat={self.chat_retention_days}d, pii={self.order_pii_retention_days}d)"


class CustomerConsentLog(models.Model):
    CONSENT_VOICE_AI = "voice_ai_recording"
    CONSENT_WHATSAPP = "whatsapp_notifications"
    CONSENT_DATA_PROC = "data_processing"
    CONSENT_MARKETING = "marketing_upsell"
    CONSENT_TYPE_CHOICES = [
        (CONSENT_VOICE_AI, "Voice AI Recording & Processing"),
        (CONSENT_WHATSAPP, "WhatsApp Notifications"),
        (CONSENT_DATA_PROC, "Order & Data Processing"),
        (CONSENT_MARKETING, "Marketing & Upsell Offers"),
    ]

    CHANNEL_CHOICES = [
        ("public_web", "Public Web"),
        ("widget", "Website Widget"),
        ("whatsapp", "WhatsApp"),
        ("dashboard", "Dashboard"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="customer_consents",
        db_index=True,
    )
    customer_identifier = models.CharField(max_length=160, db_index=True)
    consent_type = models.CharField(max_length=40, choices=CONSENT_TYPE_CHOICES)
    granted = models.BooleanField(default=True)
    channel = models.CharField(max_length=24, choices=CHANNEL_CHOICES, default="public_web")
    recorded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-recorded_at",)
        indexes = [
            models.Index(fields=["company", "customer_identifier", "-recorded_at"]),
        ]

    def __str__(self):
        return f"[{self.company_id}] {self.customer_identifier} - {self.consent_type} ({self.granted})"


# ============================================================================
# Platform Owner / Super Admin Audit Log (PRD §2.1 & §10)
# ============================================================================

class PlatformAuditLog(models.Model):
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="platform_audit_actions",
    )
    actor_email = models.CharField(max_length=254, blank=True, default="")
    action = models.CharField(max_length=80, db_index=True)
    target_company = models.ForeignKey(
        "companies.Company",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="platform_audit_logs",
    )
    target_company_name = models.CharField(max_length=200, blank=True, default="")
    details = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=["action", "-created_at"]),
        ]

    def __str__(self):
        return f"{self.action} -> {self.target_company_name} by {self.actor_email}"


# ============================================================================
# Staff Attendance & Suppliers Management (PRD §3 / §9 — Multi-Tenant)
# ============================================================================

class StaffAttendance(models.Model):
    STATUS_PRESENT = "present"
    STATUS_ABSENT = "absent"
    STATUS_LATE = "late"
    STATUS_HALF_DAY = "half_day"
    STATUS_ON_LEAVE = "on_leave"
    STATUS_CHOICES = [
        (STATUS_PRESENT, "Present"),
        (STATUS_ABSENT, "Absent"),
        (STATUS_LATE, "Late"),
        (STATUS_HALF_DAY, "Half Day"),
        (STATUS_ON_LEAVE, "On Leave"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="staff_attendances",
        db_index=True,
    )
    staff_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="attendance_records",
    )
    date = models.DateField(db_index=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PRESENT)
    check_in_time = models.TimeField(null=True, blank=True)
    check_out_time = models.TimeField(null=True, blank=True)
    notes = models.CharField(max_length=255, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-date", "staff_user_id")
        constraints = [
            models.UniqueConstraint(
                fields=["company", "staff_user", "date"],
                name="unique_staff_attendance_per_company_day",
            )
        ]

    def __str__(self):
        return f"{self.staff_user_id} ({self.date}) - {self.status}"


class Supplier(models.Model):
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="suppliers",
        db_index=True,
    )
    name = models.CharField(max_length=200)
    contact_person = models.CharField(max_length=160, blank=True, default="")
    phone = models.CharField(max_length=40, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    category = models.CharField(max_length=100, blank=True, default="")
    address = models.TextField(blank=True, default="")
    payment_terms = models.CharField(max_length=80, blank=True, default="")
    is_active = models.BooleanField(default=True)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)
        indexes = [
            models.Index(fields=["company", "is_active", "category"]),
        ]

    def __str__(self):
        return f"{self.name} ({self.category or 'General'})"


# ============================================================================
# Restaurant Customers CRM & Guest Profiles (Module 6 — Multi-Tenant)
# ============================================================================

class RestaurantGuestProfile(models.Model):
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="restaurant_guest_profiles",
        db_index=True,
    )
    phone = models.CharField(max_length=40, db_index=True)
    display_phone = models.CharField(max_length=40, blank=True, default="")
    name = models.CharField(max_length=160, blank=True, default="")
    dietary_notes = models.TextField(blank=True, default="")
    tags = models.JSONField(default=list, blank=True)
    is_vip_override = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at",)
        constraints = [
            models.UniqueConstraint(
                fields=["company", "phone"],
                name="unique_restaurant_guest_profile_per_company",
            )
        ]
        indexes = [
            models.Index(fields=["company", "phone"], name="op_rgp_comp_phone_idx"),
        ]

    def __str__(self):
        return f"{self.name or self.phone} ({self.company_id})"


# ============================================================================
# Restaurant Suppliers & Operating Expenses (Production Hardening — Multi-Tenant)
# ============================================================================

class RestaurantSupplier(models.Model):
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="restaurant_suppliers",
        db_index=True,
    )
    name = models.CharField(max_length=200)
    contact_person = models.CharField(max_length=160, blank=True, default="")
    phone = models.CharField(max_length=40, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    address = models.TextField(blank=True, default="")
    category = models.CharField(max_length=80, blank=True, default="General")
    notes = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)
        indexes = [
            models.Index(fields=["company", "is_active"], name="op_rsup_comp_act_idx"),
        ]

    def __str__(self):
        return f"{self.name} ({self.category or 'General'})"


class RestaurantExpense(models.Model):
    CAT_INVENTORY = "inventory_purchase"
    CAT_CLEANING = "cleaning_maintenance"
    CAT_UTENSILS = "utensils_equipment"
    CAT_UTILITIES = "utilities"
    CAT_STAFF_WAGES = "staff_wages"
    CAT_RENT = "rent"
    CAT_MARKETING = "marketing"
    CAT_OTHER = "other"

    CATEGORY_CHOICES = [
        (CAT_INVENTORY, "Inventory / Stock Purchase"),
        (CAT_CLEANING, "Cleaning & Maintenance"),
        (CAT_UTENSILS, "Utensils & Kitchen Equipment"),
        (CAT_UTILITIES, "Utilities (Gas / Electricity / Water)"),
        (CAT_STAFF_WAGES, "Staff Wages & Tips"),
        (CAT_RENT, "Rent & Lease"),
        (CAT_MARKETING, "Marketing & Promotions"),
        (CAT_OTHER, "Other Operating Expense"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="restaurant_expenses",
        db_index=True,
    )
    title = models.CharField(max_length=200)
    category = models.CharField(max_length=40, choices=CATEGORY_CHOICES, default=CAT_OTHER, db_index=True)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    expense_date = models.DateField(db_index=True)
    supplier = models.ForeignKey(
        RestaurantSupplier,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="expenses",
    )
    notes = models.TextField(blank=True, default="")
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="recorded_restaurant_expenses",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-expense_date", "-created_at")
        indexes = [
            models.Index(fields=["company", "expense_date"], name="op_rexp_comp_date_idx"),
            models.Index(fields=["company", "category"], name="op_rexp_comp_cat_idx"),
        ]

    def __str__(self):
        return f"{self.title} - Rs. {self.amount} ({self.expense_date})"














# ============================================================================
# Hospital Module 1: Wards, Live Bed Map & IPD Admissions (Multi-Tenant)
# ============================================================================

class HospitalWard(models.Model):
    WARD_ICU = "icu"
    WARD_GENERAL = "general"
    WARD_PRIVATE = "private"
    WARD_SEMI_PRIVATE = "semi_private"
    WARD_EMERGENCY = "emergency"
    WARD_MATERNITY = "maternity"
    WARD_PEDIATRIC = "pediatric"

    WARD_TYPE_CHOICES = [
        (WARD_ICU, "ICU"),
        (WARD_GENERAL, "General Ward"),
        (WARD_PRIVATE, "Private Suites"),
        (WARD_SEMI_PRIVATE, "Semi-Private"),
        (WARD_EMERGENCY, "Emergency"),
        (WARD_MATERNITY, "Maternity"),
        (WARD_PEDIATRIC, "Pediatric"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="hospital_wards",
        db_index=True,
    )
    department = models.ForeignKey(
        HospitalDepartment,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="wards",
    )
    name = models.CharField(max_length=160)
    ward_type = models.CharField(max_length=24, choices=WARD_TYPE_CHOICES, default=WARD_GENERAL)
    daily_bed_rate = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    floor = models.CharField(max_length=80, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name",)
        indexes = [
            models.Index(fields=["company", "is_active"], name="op_hward_comp_act_idx"),
        ]

    def __str__(self):
        return f"{self.name} ({self.get_ward_type_display()})"


class HospitalBed(models.Model):
    STATUS_AVAILABLE = "available"
    STATUS_OCCUPIED = "occupied"
    STATUS_CLEANING = "cleaning"
    STATUS_MAINTENANCE = "maintenance"

    STATUS_CHOICES = [
        (STATUS_AVAILABLE, "Available"),
        (STATUS_OCCUPIED, "Occupied"),
        (STATUS_CLEANING, "Cleaning"),
        (STATUS_MAINTENANCE, "Maintenance"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="hospital_beds",
        db_index=True,
    )
    ward = models.ForeignKey(
        HospitalWard,
        on_delete=models.CASCADE,
        related_name="beds",
    )
    bed_number = models.CharField(max_length=40)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_AVAILABLE,
        db_index=True,
    )
    patient = models.ForeignKey(
        "HospitalPatient",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="bed_allocations",
    )
    current_patient_name = models.CharField(max_length=160, blank=True, default="")
    current_patient_phone = models.CharField(max_length=40, blank=True, default="")
    admitted_at = models.DateTimeField(null=True, blank=True)
    attending_doctor = models.CharField(max_length=160, blank=True, default="")
    admission_notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("bed_number",)
        constraints = [
            models.UniqueConstraint(
                fields=["company", "ward", "bed_number"],
                name="unique_hospital_bed_per_ward",
            )
        ]
        indexes = [
            models.Index(fields=["company", "status"], name="op_hbed_comp_st_idx"),
        ]

    def __str__(self):
        return f"{self.ward.name} - {self.bed_number} ({self.status})"


class HospitalAdmission(models.Model):
    STATUS_ADMITTED = "admitted"
    STATUS_DISCHARGED = "discharged"

    STATUS_CHOICES = [
        (STATUS_ADMITTED, "Admitted"),
        (STATUS_DISCHARGED, "Discharged"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="hospital_admissions",
        db_index=True,
    )
    bed = models.ForeignKey(
        HospitalBed,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="admissions",
    )
    patient = models.ForeignKey(
        "HospitalPatient",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="admissions",
    )
    patient_name = models.CharField(max_length=160)
    patient_phone = models.CharField(max_length=40, blank=True, default="")
    attending_doctor = models.CharField(max_length=160, blank=True, default="")
    diagnosis = models.TextField(blank=True, default="")
    admitted_at = models.DateTimeField(auto_now_add=True)
    discharged_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_ADMITTED,
        db_index=True,
    )
    daily_rate = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    total_bed_charges = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    notes = models.TextField(blank=True, default="")

    class Meta:
        ordering = ("-admitted_at",)
        indexes = [
            models.Index(fields=["company", "status", "-admitted_at"], name="op_hadm_comp_st_idx"),
        ]

    def __str__(self):
        return f"{self.patient_name} ({self.status})"


# ============================================================================
# Hospital Module 2: Doctors Directory & Weekly OPD Schedules (Multi-Tenant)
# ============================================================================

class HospitalDoctor(models.Model):
    STATUS_AVAILABLE = "available"
    STATUS_IN_OPD = "in_opd"
    STATUS_ON_LEAVE = "on_leave"
    STATUS_OFF_DUTY = "off_duty"

    AVAILABILITY_CHOICES = [
        (STATUS_AVAILABLE, "Available"),
        (STATUS_IN_OPD, "In OPD"),
        (STATUS_ON_LEAVE, "On Leave"),
        (STATUS_OFF_DUTY, "Off Duty"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="hospital_doctors",
        db_index=True,
    )
    department = models.ForeignKey(
        HospitalDepartment,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="hospital_doctors",
    )
    full_name = models.CharField(max_length=160)
    specialization = models.CharField(max_length=160, blank=True, default="")
    qualification = models.CharField(max_length=200, blank=True, default="")
    license_number = models.CharField(max_length=80, blank=True, default="")
    phone = models.CharField(max_length=40, blank=True, default="")
    email = models.EmailField(blank=True, default="")
    consultation_fee = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    follow_up_fee = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    slot_duration_minutes = models.PositiveIntegerField(default=15)
    availability_status = models.CharField(
        max_length=20,
        choices=AVAILABILITY_CHOICES,
        default=STATUS_AVAILABLE,
        db_index=True,
    )
    room_number = models.CharField(max_length=60, blank=True, default="")
    bio = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("full_name",)
        indexes = [
            models.Index(fields=["company", "availability_status"], name="op_hdoc_comp_st_idx"),
        ]

    def __str__(self):
        return f"{self.full_name} ({self.specialization or 'General'})"


class HospitalDoctorSchedule(models.Model):
    DAY_CHOICES = [
        ("mon", "Monday"),
        ("tue", "Tuesday"),
        ("wed", "Wednesday"),
        ("thu", "Thursday"),
        ("fri", "Friday"),
        ("sat", "Saturday"),
        ("sun", "Sunday"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="hospital_doctor_schedules",
        db_index=True,
    )
    doctor = models.ForeignKey(
        HospitalDoctor,
        on_delete=models.CASCADE,
        related_name="schedules",
    )
    day_of_week = models.CharField(max_length=8, choices=DAY_CHOICES)
    start_time = models.TimeField()
    end_time = models.TimeField()
    max_patients = models.PositiveIntegerField(default=20)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ("day_of_week", "start_time")
        constraints = [
            models.UniqueConstraint(
                fields=["doctor", "day_of_week", "start_time"],
                name="unique_hospital_doctor_schedule_slot",
            )
        ]

    def __str__(self):
        return f"{self.doctor.full_name} — {self.day_of_week} {self.start_time}-{self.end_time}"


# ============================================================================
# Hospital Module 3: OPD Appointments & Live Token Queue (Multi-Tenant)
# ============================================================================

class HospitalAppointment(models.Model):
    VISIT_NEW = "new"
    VISIT_FOLLOW_UP = "follow_up"
    VISIT_EMERGENCY = "emergency"
    VISIT_TYPE_CHOICES = [
        (VISIT_NEW, "New Visit"),
        (VISIT_FOLLOW_UP, "Follow-up"),
        (VISIT_EMERGENCY, "Emergency"),
    ]

    STATUS_BOOKED = "booked"
    STATUS_CHECKED_IN = "checked_in"
    STATUS_IN_CONSULTATION = "in_consultation"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"
    STATUS_NO_SHOW = "no_show"
    STATUS_CHOICES = [
        (STATUS_BOOKED, "Booked"),
        (STATUS_CHECKED_IN, "Checked In"),
        (STATUS_IN_CONSULTATION, "In Consultation"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_CANCELLED, "Cancelled"),
        (STATUS_NO_SHOW, "No Show"),
    ]

    PAYMENT_UNPAID = "unpaid"
    PAYMENT_PAID = "paid"
    PAYMENT_STATUS_CHOICES = [
        (PAYMENT_UNPAID, "Unpaid"),
        (PAYMENT_PAID, "Paid"),
    ]

    SOURCE_WALK_IN = "walk_in"
    SOURCE_PHONE = "phone"
    SOURCE_WHATSAPP_AI = "whatsapp_ai"
    SOURCE_WEB_VOICE_AI = "web_voice_ai"
    BOOKING_SOURCE_CHOICES = [
        (SOURCE_WALK_IN, "Walk-in"),
        (SOURCE_PHONE, "Phone"),
        (SOURCE_WHATSAPP_AI, "WhatsApp AI"),
        (SOURCE_WEB_VOICE_AI, "Website Voice AI"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="hospital_appointments",
        db_index=True,
    )
    doctor = models.ForeignKey(
        HospitalDoctor,
        on_delete=models.CASCADE,
        related_name="appointments",
    )
    department = models.ForeignKey(
        HospitalDepartment,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="hospital_appointments",
    )
    patient = models.ForeignKey(
        "HospitalPatient",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="appointments",
    )
    patient_name = models.CharField(max_length=255)
    patient_phone = models.CharField(max_length=50)
    patient_age = models.PositiveIntegerField(null=True, blank=True)
    patient_gender = models.CharField(max_length=20, blank=True, default="")
    appointment_date = models.DateField(db_index=True)
    appointment_time = models.TimeField(null=True, blank=True)
    token_number = models.PositiveIntegerField()
    visit_type = models.CharField(max_length=20, choices=VISIT_TYPE_CHOICES, default=VISIT_NEW)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=STATUS_BOOKED, db_index=True)
    consultation_fee = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    payment_status = models.CharField(max_length=16, choices=PAYMENT_STATUS_CHOICES, default=PAYMENT_UNPAID)
    booking_source = models.CharField(max_length=24, choices=BOOKING_SOURCE_CHOICES, default=SOURCE_WALK_IN)
    chief_complaint = models.TextField(blank=True, default="")
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("appointment_date", "token_number", "id")
        indexes = [
            models.Index(
                fields=["company", "appointment_date", "doctor", "status"],
                name="op_hapt_comp_dt_doc_st_idx",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "doctor", "appointment_date", "token_number"],
                name="unique_hospital_appt_token_per_doc_day",
            )
        ]

    def __str__(self):
        return f"Token #{self.token_number} — {self.patient_name} ({self.doctor.full_name}, {self.appointment_date})"


# ============================================================================
# Hospital Module 4: Patients Directory (EMR) & Digital Prescriptions
# ============================================================================

class HospitalPatient(models.Model):
    GENDER_MALE = "male"
    GENDER_FEMALE = "female"
    GENDER_OTHER = "other"
    GENDER_CHOICES = [
        (GENDER_MALE, "Male"),
        (GENDER_FEMALE, "Female"),
        (GENDER_OTHER, "Other"),
    ]

    BLOOD_UNKNOWN = "unknown"
    BLOOD_GROUP_CHOICES = [
        ("A+", "A+"),
        ("A-", "A-"),
        ("B+", "B+"),
        ("B-", "B-"),
        ("AB+", "AB+"),
        ("AB-", "AB-"),
        ("O+", "O+"),
        ("O-", "O-"),
        (BLOOD_UNKNOWN, "Unknown"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="hospital_patients",
        db_index=True,
    )
    mrn = models.CharField(max_length=40)
    full_name = models.CharField(max_length=255)
    phone = models.CharField(max_length=50)
    cnic = models.CharField(max_length=30, blank=True, default="")
    age = models.PositiveIntegerField(null=True, blank=True)
    gender = models.CharField(max_length=20, choices=GENDER_CHOICES, blank=True, default="")
    blood_group = models.CharField(max_length=12, choices=BLOOD_GROUP_CHOICES, default=BLOOD_UNKNOWN)
    allergies = models.TextField(blank=True, default="")
    chronic_conditions = models.TextField(blank=True, default="")
    emergency_contact_name = models.CharField(max_length=255, blank=True, default="")
    emergency_contact_phone = models.CharField(max_length=50, blank=True, default="")
    address = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "full_name")
        indexes = [
            models.Index(fields=["company", "phone"], name="op_hpat_comp_phone_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "mrn"],
                name="unique_hospital_patient_mrn_per_company",
            )
        ]

    def __str__(self):
        return f"{self.mrn} — {self.full_name}"


class HospitalPrescription(models.Model):
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="hospital_prescriptions",
        db_index=True,
    )
    rx_number = models.CharField(max_length=40)
    patient = models.ForeignKey(
        HospitalPatient,
        on_delete=models.CASCADE,
        related_name="prescriptions",
    )
    doctor = models.ForeignKey(
        HospitalDoctor,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="prescriptions",
    )
    appointment = models.ForeignKey(
        HospitalAppointment,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="prescriptions",
    )
    vitals = models.JSONField(default=dict, blank=True)
    diagnosis = models.TextField()
    medications = models.JSONField(default=list, blank=True)
    lab_tests_advised = models.TextField(blank=True, default="")
    clinical_notes = models.TextField(blank=True, default="")
    follow_up_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=["company", "-created_at"], name="op_hrx_comp_created_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "rx_number"],
                name="unique_hospital_rx_per_company",
            )
        ]

    def __str__(self):
        return f"{self.rx_number} — {self.patient.full_name}"


# ============================================================================
# Hospital Module 5: Lab Tests Catalog & Diagnostic Orders / Reports
# ============================================================================

class HospitalLabTestCatalog(models.Model):
    CAT_HEMATOLOGY = "hematology"
    CAT_BIOCHEMISTRY = "biochemistry"
    CAT_RADIOLOGY = "radiology"
    CAT_CARDIOLOGY = "cardiology"
    CAT_MICROBIOLOGY = "microbiology"
    CAT_OTHER = "other"
    CATEGORY_CHOICES = [
        (CAT_HEMATOLOGY, "Hematology"),
        (CAT_BIOCHEMISTRY, "Biochemistry"),
        (CAT_RADIOLOGY, "Radiology"),
        (CAT_CARDIOLOGY, "Cardiology"),
        (CAT_MICROBIOLOGY, "Microbiology"),
        (CAT_OTHER, "Other"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="hospital_lab_catalog",
        db_index=True,
    )
    test_code = models.CharField(max_length=40)
    name = models.CharField(max_length=255)
    category = models.CharField(max_length=40, choices=CATEGORY_CHOICES, default=CAT_HEMATOLOGY)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    normal_range = models.CharField(max_length=255, blank=True, default="")
    unit = models.CharField(max_length=50, blank=True, default="")
    turnaround_hours = models.PositiveIntegerField(default=24)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("category", "name")
        constraints = [
            models.UniqueConstraint(
                fields=["company", "test_code"],
                name="unique_hospital_lab_test_code_per_company",
            )
        ]

    def __str__(self):
        return f"{self.test_code} — {self.name}"


class HospitalLabOrder(models.Model):
    PAYMENT_UNPAID = "unpaid"
    PAYMENT_PAID = "paid"
    PAYMENT_STATUS_CHOICES = [
        (PAYMENT_UNPAID, "Unpaid"),
        (PAYMENT_PAID, "Paid"),
    ]

    STATUS_ORDERED = "ordered"
    STATUS_SAMPLE_COLLECTED = "sample_collected"
    STATUS_IN_PROGRESS = "in_progress"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_ORDERED, "Ordered"),
        (STATUS_SAMPLE_COLLECTED, "Sample Collected"),
        (STATUS_IN_PROGRESS, "In Progress"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    FLAG_NORMAL = "normal"
    FLAG_ABNORMAL = "abnormal"
    FLAG_CRITICAL = "critical"
    FLAG_PENDING = "pending"
    RESULT_FLAG_CHOICES = [
        (FLAG_NORMAL, "Normal"),
        (FLAG_ABNORMAL, "Abnormal"),
        (FLAG_CRITICAL, "Critical"),
        (FLAG_PENDING, "Pending"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="hospital_lab_orders",
        db_index=True,
    )
    order_number = models.CharField(max_length=40)
    patient = models.ForeignKey(
        HospitalPatient,
        on_delete=models.CASCADE,
        related_name="lab_orders",
    )
    doctor = models.ForeignKey(
        HospitalDoctor,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="lab_orders",
    )
    test = models.ForeignKey(
        HospitalLabTestCatalog,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="orders",
    )
    test_name = models.CharField(max_length=255)
    category = models.CharField(max_length=40, default="other")
    fee = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    payment_status = models.CharField(max_length=16, choices=PAYMENT_STATUS_CHOICES, default=PAYMENT_UNPAID)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=STATUS_ORDERED, db_index=True)
    result_value = models.TextField(blank=True, default="")
    normal_range = models.CharField(max_length=255, blank=True, default="")
    result_flag = models.CharField(max_length=20, choices=RESULT_FLAG_CHOICES, default=FLAG_PENDING)
    technician_notes = models.TextField(blank=True, default="")
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=["company", "status", "created_at"], name="op_hlab_comp_st_dt_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "order_number"],
                name="unique_hospital_lab_order_num_per_company",
            )
        ]

    def __str__(self):
        return f"{self.order_number} — {self.test_name} ({self.patient.full_name})"


# ============================================================================
# Pharmacy Vertical — Module 1: Medicine Inventory & Batches (Multi-Tenant)
# ============================================================================

class PharmacyMedicine(models.Model):
    CAT_TABLET = "tablet"
    CAT_CAPSULE = "capsule"
    CAT_SYRUP = "syrup"
    CAT_INJECTION = "injection"
    CAT_OINTMENT = "ointment"
    CAT_DROPS = "drops"
    CAT_DEVICE = "device"
    CAT_OTC = "otc"
    CAT_OTHER = "other"

    CATEGORY_CHOICES = [
        (CAT_TABLET, "Tablet"),
        (CAT_CAPSULE, "Capsule"),
        (CAT_SYRUP, "Syrup"),
        (CAT_INJECTION, "Injection"),
        (CAT_OINTMENT, "Ointment"),
        (CAT_DROPS, "Drops"),
        (CAT_DEVICE, "Medical Device"),
        (CAT_OTC, "OTC"),
        (CAT_OTHER, "Other"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="pharmacy_medicines",
        db_index=True,
    )
    brand_name = models.CharField(max_length=255)
    generic_name = models.CharField(max_length=255, blank=True, default="")
    sku = models.CharField(max_length=64)
    category = models.CharField(max_length=24, choices=CATEGORY_CHOICES, default=CAT_TABLET)
    manufacturer = models.CharField(max_length=160, blank=True, default="")
    dosage_strength = models.CharField(max_length=80, blank=True, default="")
    requires_prescription = models.BooleanField(default=False)
    reorder_level = models.PositiveIntegerField(default=10)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("brand_name", "id")
        indexes = [
            models.Index(fields=["company", "category", "is_active"], name="op_pmed_comp_cat_act_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "sku"],
                name="unique_pharmacy_med_sku_per_company",
            )
        ]

    def __str__(self):
        return f"{self.brand_name} ({self.dosage_strength or self.sku})"

    @property
    def total_stock(self) -> int:
        return sum(int(b.quantity_available or 0) for b in self.batches.all())

    @property
    def is_low_stock(self) -> bool:
        return self.total_stock <= int(self.reorder_level or 0)

    @property
    def nearest_expiry(self):
        dates = [b.expiry_date for b in self.batches.all() if (b.quantity_available or 0) > 0 and b.expiry_date]
        return min(dates) if dates else None

    @property
    def expiring_soon(self) -> bool:
        return any(b.expiring_soon and (b.quantity_available or 0) > 0 for b in self.batches.all())

    @property
    def is_expired(self) -> bool:
        return any(b.is_expired and (b.quantity_available or 0) > 0 for b in self.batches.all())


class PharmacyBatch(models.Model):
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="pharmacy_batches",
        db_index=True,
    )
    medicine = models.ForeignKey(
        PharmacyMedicine,
        on_delete=models.CASCADE,
        related_name="batches",
    )
    batch_number = models.CharField(max_length=80)
    expiry_date = models.DateField(db_index=True)
    quantity_available = models.PositiveIntegerField(default=0)
    cost_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    retail_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    supplier_name = models.CharField(max_length=160, blank=True, default="")
    received_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ("expiry_date", "id")
        indexes = [
            models.Index(fields=["company", "expiry_date"], name="op_pbat_comp_exp_idx"),
        ]

    def __str__(self):
        return f"{self.medicine.brand_name} — Batch {self.batch_number} (exp {self.expiry_date})"

    @property
    def is_expired(self) -> bool:
        if not self.expiry_date:
            return False
        return self.expiry_date < timezone.localdate()

    @property
    def expiring_soon(self) -> bool:
        if not self.expiry_date:
            return False
        from datetime import timedelta
        today = timezone.localdate()
        return today <= self.expiry_date <= (today + timedelta(days=30))


# ============================================================================
# Pharmacy Vertical — Modules 2–4: Orders/POS, Rx Verification & Customers/Refills
# ============================================================================

class PharmacyCustomer(models.Model):
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="pharmacy_customers",
        db_index=True,
    )
    full_name = models.CharField(max_length=255)
    phone = models.CharField(max_length=50)
    email = models.EmailField(blank=True, default="")
    address = models.TextField(blank=True, default="")
    allergies = models.TextField(blank=True, default="")
    chronic_conditions = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "full_name")
        indexes = [
            models.Index(fields=["company", "phone"], name="op_pcust_comp_phone_idx"),
        ]

    def __str__(self):
        return f"{self.full_name} ({self.phone})"


class PharmacyOrder(models.Model):
    TYPE_WALK_IN = "walk_in"
    TYPE_DELIVERY = "delivery"
    TYPE_PICKUP = "pickup"
    ORDER_TYPE_CHOICES = [
        (TYPE_WALK_IN, "Walk-in"),
        (TYPE_DELIVERY, "Delivery"),
        (TYPE_PICKUP, "Pickup"),
    ]

    SRC_POS = "pos"
    SRC_WHATSAPP = "whatsapp"
    SRC_WEB_AGENT = "web_agent"
    SRC_DASHBOARD = "dashboard"
    SOURCE_CHOICES = [
        (SRC_POS, "POS"),
        (SRC_WHATSAPP, "WhatsApp AI"),
        (SRC_WEB_AGENT, "Web Voice AI"),
        (SRC_DASHBOARD, "Dashboard"),
    ]

    STATUS_PENDING = "pending"
    STATUS_AWAITING_RX = "awaiting_rx"
    STATUS_RX_APPROVED = "rx_approved"
    STATUS_PACKED = "packed"
    STATUS_OUT_FOR_DELIVERY = "out_for_delivery"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"
    STATUS_RX_REJECTED = "rx_rejected"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_AWAITING_RX, "Awaiting Rx"),
        (STATUS_RX_APPROVED, "Rx Approved"),
        (STATUS_PACKED, "Packed"),
        (STATUS_OUT_FOR_DELIVERY, "Out for Delivery"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_CANCELLED, "Cancelled"),
        (STATUS_RX_REJECTED, "Rx Rejected"),
    ]

    PAYMENT_UNPAID = "unpaid"
    PAYMENT_PAID = "paid"
    PAYMENT_STATUS_CHOICES = [
        (PAYMENT_UNPAID, "Unpaid"),
        (PAYMENT_PAID, "Paid"),
    ]

    METHOD_CASH = "cash"
    METHOD_CARD = "card"
    METHOD_ONLINE = "online"
    METHOD_COD = "cod"
    PAYMENT_METHOD_CHOICES = [
        (METHOD_CASH, "Cash"),
        (METHOD_CARD, "Card"),
        (METHOD_ONLINE, "Online"),
        (METHOD_COD, "Cash on Delivery"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="pharmacy_orders",
        db_index=True,
    )
    order_number = models.CharField(max_length=40)
    customer = models.ForeignKey(
        PharmacyCustomer,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="orders",
    )
    customer_name = models.CharField(max_length=255)
    customer_phone = models.CharField(max_length=50, blank=True, default="")
    delivery_address = models.TextField(blank=True, default="")
    order_type = models.CharField(max_length=20, choices=ORDER_TYPE_CHOICES, default=TYPE_WALK_IN)
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default=SRC_POS)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    requires_rx = models.BooleanField(default=False)
    stock_deducted = models.BooleanField(default=False)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    delivery_fee = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    payment_status = models.CharField(max_length=16, choices=PAYMENT_STATUS_CHOICES, default=PAYMENT_UNPAID)
    payment_method = models.CharField(max_length=16, choices=PAYMENT_METHOD_CHOICES, default=METHOD_CASH)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=["company", "status", "created_at"], name="op_pord_comp_st_dt_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "order_number"],
                name="unique_pharmacy_order_num_per_company",
            )
        ]

    def __str__(self):
        return f"{self.order_number} — {self.customer_name} ({self.status})"


class PharmacyOrderItem(models.Model):
    order = models.ForeignKey(
        PharmacyOrder,
        on_delete=models.CASCADE,
        related_name="items",
    )
    medicine = models.ForeignKey(
        PharmacyMedicine,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="order_items",
    )
    batch = models.ForeignKey(
        PharmacyBatch,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="order_items",
    )
    batch_allocations = models.JSONField(default=list, blank=True)
    medicine_name = models.CharField(max_length=255)
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    line_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    requires_prescription = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.quantity}x {self.medicine_name} ({self.order.order_number})"


class PharmacyPrescriptionUpload(models.Model):
    STATUS_PENDING = "pending"
    STATUS_APPROVED = "approved"
    STATUS_REJECTED = "rejected"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending Review"),
        (STATUS_APPROVED, "Approved"),
        (STATUS_REJECTED, "Rejected"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="pharmacy_rx_uploads",
        db_index=True,
    )
    order = models.ForeignKey(
        PharmacyOrder,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rx_uploads",
    )
    customer = models.ForeignKey(
        PharmacyCustomer,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="rx_uploads",
    )
    customer_name = models.CharField(max_length=255)
    customer_phone = models.CharField(max_length=50, blank=True, default="")
    image_url = models.TextField(blank=True, default="")
    doctor_name = models.CharField(max_length=160, blank=True, default="")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="reviewed_pharmacy_rx",
    )
    review_notes = models.TextField(blank=True, default="")
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=["company", "status", "created_at"], name="op_prx_comp_st_dt_idx"),
        ]

    def __str__(self):
        return f"Rx #{self.id} — {self.customer_name} ({self.status})"


class PharmacyRefillReminder(models.Model):
    STATUS_UPCOMING = "upcoming"
    STATUS_REMINDED = "reminded"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_UPCOMING, "Upcoming"),
        (STATUS_REMINDED, "Reminded"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="pharmacy_refills",
        db_index=True,
    )
    customer = models.ForeignKey(
        PharmacyCustomer,
        on_delete=models.CASCADE,
        related_name="refill_reminders",
    )
    medicine = models.ForeignKey(
        PharmacyMedicine,
        on_delete=models.CASCADE,
        related_name="refill_reminders",
    )
    dosage_days = models.PositiveIntegerField(default=30)
    next_refill_date = models.DateField(db_index=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_UPCOMING, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("next_refill_date", "id")
        indexes = [
            models.Index(fields=["company", "status", "next_refill_date"], name="op_pref_comp_st_dt_idx"),
        ]

    def __str__(self):
        return f"Refill: {self.customer.full_name} — {self.medicine.brand_name} ({self.next_refill_date})"


# ============================================================================
# Clinic Vertical Models (Strictly Multi-Tenant Isolated via Company)
# ============================================================================

class ClinicDoctor(models.Model):
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="clinic_doctors",
        db_index=True,
    )
    full_name = models.CharField(max_length=255)
    specialization = models.CharField(max_length=160, blank=True, default="General Physician")
    qualification = models.CharField(max_length=255, blank=True, default="")
    consultation_fee = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("1500.00"))
    follow_up_fee = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("800.00"))
    room_number = models.CharField(max_length=50, blank=True, default="")
    available_days = models.JSONField(default=list, blank=True)
    start_time = models.TimeField(null=True, blank=True)
    end_time = models.TimeField(null=True, blank=True)
    slot_duration_minutes = models.PositiveIntegerField(default=15)
    phone = models.CharField(max_length=50, blank=True, default="")
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("full_name", "id")
        indexes = [
            models.Index(fields=["company", "is_active"], name="op_cdoc_comp_act_idx"),
        ]

    def __str__(self):
        return f"{self.full_name} ({self.specialization})"


class ClinicService(models.Model):
    CAT_CONSULTATION = "consultation"
    CAT_PROCEDURE = "procedure"
    CAT_DIAGNOSTIC = "diagnostic"
    CAT_FOLLOW_UP = "follow_up"
    CAT_OTHER = "other"
    CATEGORY_CHOICES = [
        (CAT_CONSULTATION, "Consultation"),
        (CAT_PROCEDURE, "Procedure"),
        (CAT_DIAGNOSTIC, "Diagnostic"),
        (CAT_FOLLOW_UP, "Follow-Up"),
        (CAT_OTHER, "Other"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="clinic_services",
        db_index=True,
    )
    name = models.CharField(max_length=200)
    category = models.CharField(max_length=32, choices=CATEGORY_CHOICES, default=CAT_CONSULTATION)
    price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    duration_minutes = models.PositiveIntegerField(default=15)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("category", "name")
        indexes = [
            models.Index(fields=["company", "is_active"], name="op_csrv_comp_act_idx"),
        ]

    def __str__(self):
        return f"{self.name} (Rs. {self.price})"


class ClinicPatient(models.Model):
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="clinic_patients",
        db_index=True,
    )
    patient_code = models.CharField(max_length=40)
    full_name = models.CharField(max_length=255)
    phone = models.CharField(max_length=50, db_index=True)
    gender = models.CharField(max_length=20, blank=True, default="")
    age = models.PositiveIntegerField(null=True, blank=True)
    blood_group = models.CharField(max_length=12, blank=True, default="")
    allergies = models.TextField(blank=True, default="")
    medical_history = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "full_name")
        indexes = [
            models.Index(fields=["company", "phone"], name="op_cpat_comp_phone_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "patient_code"],
                name="unique_clinic_patient_code_per_company",
            )
        ]

    def __str__(self):
        return f"{self.patient_code} — {self.full_name}"


class ClinicAppointment(models.Model):
    VISIT_NEW = "new"
    VISIT_FOLLOW_UP = "follow_up"
    VISIT_PROCEDURE = "procedure"
    VISIT_TYPE_CHOICES = [
        (VISIT_NEW, "New Visit"),
        (VISIT_FOLLOW_UP, "Follow-Up"),
        (VISIT_PROCEDURE, "Procedure"),
    ]

    SRC_RECEPTION = "reception"
    SRC_WHATSAPP = "whatsapp"
    SRC_WEB_AGENT = "web_agent"
    SRC_DASHBOARD = "dashboard"
    SOURCE_CHOICES = [
        (SRC_RECEPTION, "Reception"),
        (SRC_WHATSAPP, "WhatsApp AI"),
        (SRC_WEB_AGENT, "Web Voice AI"),
        (SRC_DASHBOARD, "Dashboard"),
    ]

    STATUS_SCHEDULED = "scheduled"
    STATUS_CHECKED_IN = "checked_in"
    STATUS_IN_CONSULTATION = "in_consultation"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"
    STATUS_NO_SHOW = "no_show"
    STATUS_CHOICES = [
        (STATUS_SCHEDULED, "Scheduled"),
        (STATUS_CHECKED_IN, "Checked In"),
        (STATUS_IN_CONSULTATION, "In Consultation"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_CANCELLED, "Cancelled"),
        (STATUS_NO_SHOW, "No Show"),
    ]

    PAYMENT_UNPAID = "unpaid"
    PAYMENT_PAID = "paid"
    PAYMENT_STATUS_CHOICES = [
        (PAYMENT_UNPAID, "Unpaid"),
        (PAYMENT_PAID, "Paid"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="clinic_appointments",
        db_index=True,
    )
    doctor = models.ForeignKey(
        ClinicDoctor,
        on_delete=models.CASCADE,
        related_name="appointments",
    )
    patient = models.ForeignKey(
        ClinicPatient,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="appointments",
    )
    service = models.ForeignKey(
        ClinicService,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="appointments",
    )
    patient_name = models.CharField(max_length=255)
    patient_phone = models.CharField(max_length=50, blank=True, default="")
    appointment_date = models.DateField(db_index=True)
    appointment_time = models.TimeField(null=True, blank=True)
    token_number = models.PositiveIntegerField(default=1)
    visit_type = models.CharField(max_length=20, choices=VISIT_TYPE_CHOICES, default=VISIT_NEW)
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default=SRC_RECEPTION)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=STATUS_SCHEDULED, db_index=True)
    fee = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    payment_status = models.CharField(max_length=16, choices=PAYMENT_STATUS_CHOICES, default=PAYMENT_UNPAID)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("appointment_date", "token_number", "id")
        indexes = [
            models.Index(fields=["company", "appointment_date", "status"], name="op_capt_comp_dt_st_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "doctor", "appointment_date", "token_number"],
                name="unique_clinic_appt_token_per_doc_day",
            )
        ]

    def __str__(self):
        return f"Token #{self.token_number} — {self.patient_name} ({self.doctor.full_name})"


class ClinicPrescription(models.Model):
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="clinic_prescriptions",
        db_index=True,
    )
    rx_number = models.CharField(max_length=40)
    patient = models.ForeignKey(
        ClinicPatient,
        on_delete=models.CASCADE,
        related_name="prescriptions",
    )
    doctor = models.ForeignKey(
        ClinicDoctor,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="prescriptions",
    )
    appointment = models.ForeignKey(
        ClinicAppointment,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="prescriptions",
    )
    chief_complaint = models.TextField(blank=True, default="")
    diagnosis = models.TextField(blank=True, default="")
    vitals = models.JSONField(default=dict, blank=True)
    medications = models.JSONField(default=list, blank=True)
    advice = models.TextField(blank=True, default="")
    follow_up_date = models.DateField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=["company", "created_at"], name="op_crx_comp_dt_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "rx_number"],
                name="unique_clinic_rx_num_per_company",
            )
        ]

    def __str__(self):
        return f"{self.rx_number} — {self.patient.full_name}"


class ClinicInvoice(models.Model):
    PAYMENT_UNPAID = "unpaid"
    PAYMENT_PARTIAL = "partial"
    PAYMENT_PAID = "paid"
    PAYMENT_STATUS_CHOICES = [
        (PAYMENT_UNPAID, "Unpaid"),
        (PAYMENT_PARTIAL, "Partial"),
        (PAYMENT_PAID, "Paid"),
    ]

    METHOD_CASH = "cash"
    METHOD_CARD = "card"
    METHOD_ONLINE = "online"
    PAYMENT_METHOD_CHOICES = [
        (METHOD_CASH, "Cash"),
        (METHOD_CARD, "Card"),
        (METHOD_ONLINE, "Online"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="clinic_invoices",
        db_index=True,
    )
    invoice_number = models.CharField(max_length=40)
    patient = models.ForeignKey(
        ClinicPatient,
        on_delete=models.CASCADE,
        related_name="invoices",
    )
    appointment = models.ForeignKey(
        ClinicAppointment,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="invoices",
    )
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    discount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    payment_status = models.CharField(max_length=16, choices=PAYMENT_STATUS_CHOICES, default=PAYMENT_UNPAID, db_index=True)
    payment_method = models.CharField(max_length=16, choices=PAYMENT_METHOD_CHOICES, default=METHOD_CASH)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=["company", "payment_status", "created_at"], name="op_cinv_comp_st_dt_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "invoice_number"],
                name="unique_clinic_inv_num_per_company",
            )
        ]

    def __str__(self):
        return f"{self.invoice_number} — {self.patient.full_name} ({self.payment_status})"


class ClinicInvoiceItem(models.Model):
    invoice = models.ForeignKey(
        ClinicInvoice,
        on_delete=models.CASCADE,
        related_name="items",
    )
    service = models.ForeignKey(
        ClinicService,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="invoice_items",
    )
    description = models.CharField(max_length=255)
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0.00"))
    line_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))

    def __str__(self):
        return f"{self.quantity}x {self.description} ({self.invoice.invoice_number})"


# ============================================================================
# Retail Vertical Models (Strictly Multi-Tenant Isolated via Company)
# ============================================================================

class RetailProduct(models.Model):
    CAT_APPAREL = "apparel"
    CAT_ELECTRONICS = "electronics"
    CAT_FOOTWEAR = "footwear"
    CAT_ACCESSORIES = "accessories"
    CAT_HOME_LIVING = "home_living"
    CAT_OTHER = "other"
    CATEGORY_CHOICES = [
        (CAT_APPAREL, "Apparel & Fashion"),
        (CAT_ELECTRONICS, "Electronics & Gadgets"),
        (CAT_FOOTWEAR, "Footwear"),
        (CAT_ACCESSORIES, "Accessories"),
        (CAT_HOME_LIVING, "Home & Living"),
        (CAT_OTHER, "Other"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="retail_products",
        db_index=True,
    )
    sku = models.CharField(max_length=60)
    name = models.CharField(max_length=255)
    brand = models.CharField(max_length=120, blank=True, default="")
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES, default=CAT_OTHER, db_index=True)
    description = models.TextField(blank=True, default="")
    cost_price = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    selling_price = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    tax_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("0.00"))
    stock_qty = models.IntegerField(default=0)
    low_stock_threshold = models.IntegerField(default=5)
    barcode = models.CharField(max_length=80, blank=True, default="")
    has_variants = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name", "id")
        indexes = [
            models.Index(fields=["company", "category", "is_active"], name="op_rprod_comp_cat_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "sku"],
                name="unique_retail_product_sku_per_company",
            )
        ]

    def __str__(self):
        return f"{self.sku} — {self.name} ({self.company.name})"


class RetailVariant(models.Model):
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="retail_variants",
        db_index=True,
    )
    product = models.ForeignKey(
        RetailProduct,
        on_delete=models.CASCADE,
        related_name="variants",
    )
    variant_sku = models.CharField(max_length=80)
    size = models.CharField(max_length=40, blank=True, default="")
    color = models.CharField(max_length=40, blank=True, default="")
    spec_label = models.CharField(max_length=80, blank=True, default="")
    price_override = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    stock_qty = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True, db_index=True)

    class Meta:
        ordering = ("id",)
        indexes = [
            models.Index(fields=["company", "product", "is_active"], name="op_rvar_comp_prod_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "variant_sku"],
                name="unique_retail_variant_sku_per_company",
            )
        ]

    def __str__(self):
        parts = [p for p in (self.size, self.color, self.spec_label) if p]
        label = " / ".join(parts) if parts else self.variant_sku
        return f"{self.product.name} [{label}]"


class RetailCustomer(models.Model):
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="retail_customers",
        db_index=True,
    )
    customer_code = models.CharField(max_length=40)
    full_name = models.CharField(max_length=255)
    phone = models.CharField(max_length=50, db_index=True)
    email = models.EmailField(blank=True, default="")
    city = models.CharField(max_length=100, blank=True, default="")
    address = models.TextField(blank=True, default="")
    loyalty_points = models.IntegerField(default=0)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=["company", "phone"], name="op_rcus_comp_phone_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "customer_code"],
                name="unique_retail_customer_code_per_company",
            )
        ]

    def __str__(self):
        return f"{self.customer_code} — {self.full_name}"


class RetailOrder(models.Model):
    TYPE_POS_WALKIN = "pos_walkin"
    TYPE_DELIVERY = "delivery"
    TYPE_PICKUP = "pickup"
    ORDER_TYPE_CHOICES = [
        (TYPE_POS_WALKIN, "POS Walk-in"),
        (TYPE_DELIVERY, "Delivery"),
        (TYPE_PICKUP, "Store Pickup"),
    ]

    SOURCE_POS = "pos"
    SOURCE_WHATSAPP = "whatsapp"
    SOURCE_WEB_AGENT = "web_agent"
    SOURCE_DASHBOARD = "dashboard"
    SOURCE_CHOICES = [
        (SOURCE_POS, "POS Counter"),
        (SOURCE_WHATSAPP, "WhatsApp AI"),
        (SOURCE_WEB_AGENT, "Web Voice AI"),
        (SOURCE_DASHBOARD, "Dashboard"),
    ]

    PAY_CASH = "cash"
    PAY_CARD = "card"
    PAY_ONLINE = "online"
    PAY_COD = "cod"
    PAYMENT_METHOD_CHOICES = [
        (PAY_CASH, "Cash"),
        (PAY_CARD, "Card"),
        (PAY_ONLINE, "Online Transfer"),
        (PAY_COD, "Cash on Delivery"),
    ]

    PAY_STATUS_UNPAID = "unpaid"
    PAY_STATUS_PARTIAL = "partial"
    PAY_STATUS_PAID = "paid"
    PAY_STATUS_REFUNDED = "refunded"
    PAYMENT_STATUS_CHOICES = [
        (PAY_STATUS_UNPAID, "Unpaid"),
        (PAY_STATUS_PARTIAL, "Partial"),
        (PAY_STATUS_PAID, "Paid"),
        (PAY_STATUS_REFUNDED, "Refunded"),
    ]

    STATUS_PENDING = "pending"
    STATUS_CONFIRMED = "confirmed"
    STATUS_PACKED = "packed"
    STATUS_DISPATCHED = "dispatched"
    STATUS_DELIVERED = "delivered"
    STATUS_CANCELLED = "cancelled"
    STATUS_RETURNED = "returned"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_CONFIRMED, "Confirmed"),
        (STATUS_PACKED, "Packed"),
        (STATUS_DISPATCHED, "Dispatched"),
        (STATUS_DELIVERED, "Delivered"),
        (STATUS_CANCELLED, "Cancelled"),
        (STATUS_RETURNED, "Returned"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="retail_orders",
        db_index=True,
    )
    order_number = models.CharField(max_length=40)
    customer = models.ForeignKey(
        RetailCustomer,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="orders",
    )
    customer_name = models.CharField(max_length=255)
    customer_phone = models.CharField(max_length=50, blank=True, default="")
    order_type = models.CharField(max_length=20, choices=ORDER_TYPE_CHOICES, default=TYPE_POS_WALKIN)
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default=SOURCE_POS)
    delivery_address = models.TextField(blank=True, default="")
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    tax_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD_CHOICES, default=PAY_CASH)
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS_CHOICES, default=PAY_STATUS_PAID, db_index=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=["company", "status", "created_at"], name="op_rord_comp_st_dt_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "order_number"],
                name="unique_retail_order_num_per_company",
            )
        ]

    def __str__(self):
        return f"{self.order_number} — {self.customer_name} ({self.status})"


class RetailOrderItem(models.Model):
    order = models.ForeignKey(
        RetailOrder,
        on_delete=models.CASCADE,
        related_name="items",
    )
    product = models.ForeignKey(
        RetailProduct,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="order_items",
    )
    variant = models.ForeignKey(
        RetailVariant,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="order_items",
    )
    item_title = models.CharField(max_length=255)
    variant_label = models.CharField(max_length=160, blank=True, default="")
    quantity = models.PositiveIntegerField(default=1)
    unit_price = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    cost_price = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    line_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))

    def __str__(self):
        return f"{self.quantity}x {self.item_title} ({self.order.order_number})"


class RetailReturn(models.Model):
    STATUS_PROCESSED = "processed"
    STATUS_CHOICES = [
        (STATUS_PROCESSED, "Processed"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="retail_returns",
        db_index=True,
    )
    return_number = models.CharField(max_length=40)
    order = models.ForeignKey(
        RetailOrder,
        on_delete=models.CASCADE,
        related_name="returns",
    )
    reason = models.TextField(blank=True, default="")
    refund_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    restock_items = models.BooleanField(default=True)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=STATUS_PROCESSED)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at", "-id")
        constraints = [
            models.UniqueConstraint(
                fields=["company", "return_number"],
                name="unique_retail_return_num_per_company",
            )
        ]

    def __str__(self):
        return f"{self.return_number} — {self.order.order_number}"


# ============================================================================
# Grocery / Supermarket Vertical Models (Strictly Multi-Tenant Isolated)
# ============================================================================

class GroceryProduct(models.Model):
    CAT_PRODUCE = "produce"
    CAT_DAIRY_EGGS = "dairy_eggs"
    CAT_MEAT_POULTRY = "meat_poultry"
    CAT_BAKERY = "bakery"
    CAT_PANTRY = "pantry_staples"
    CAT_BEVERAGES = "beverages"
    CAT_FROZEN = "frozen"
    CAT_HOUSEHOLD = "household"
    CAT_OTHER = "other"
    CATEGORY_CHOICES = [
        (CAT_PRODUCE, "Fresh Produce"),
        (CAT_DAIRY_EGGS, "Dairy & Eggs"),
        (CAT_MEAT_POULTRY, "Meat & Poultry"),
        (CAT_BAKERY, "Bakery"),
        (CAT_PANTRY, "Pantry Staples"),
        (CAT_BEVERAGES, "Beverages"),
        (CAT_FROZEN, "Frozen"),
        (CAT_HOUSEHOLD, "Household & Care"),
        (CAT_OTHER, "Other"),
    ]

    UNIT_KG = "kg"
    UNIT_G = "g"
    UNIT_LITER = "liter"
    UNIT_ML = "ml"
    UNIT_PACK = "pack"
    UNIT_DOZEN = "dozen"
    UNIT_PIECE = "piece"
    UNIT_CHOICES = [
        (UNIT_KG, "kg"),
        (UNIT_G, "g"),
        (UNIT_LITER, "liter"),
        (UNIT_ML, "ml"),
        (UNIT_PACK, "pack"),
        (UNIT_DOZEN, "dozen"),
        (UNIT_PIECE, "piece"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="grocery_products",
        db_index=True,
    )
    sku = models.CharField(max_length=60)
    name = models.CharField(max_length=255)
    brand = models.CharField(max_length=120, blank=True, default="")
    category = models.CharField(max_length=30, choices=CATEGORY_CHOICES, default=CAT_OTHER, db_index=True)
    unit = models.CharField(max_length=20, choices=UNIT_CHOICES, default=UNIT_PIECE)
    cost_price = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    selling_price = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    stock_qty = models.DecimalField(max_digits=12, decimal_places=3, default=Decimal("0.000"))
    low_stock_threshold = models.DecimalField(max_digits=12, decimal_places=3, default=Decimal("5.000"))
    is_perishable = models.BooleanField(default=False)
    expiry_date = models.DateField(null=True, blank=True, db_index=True)
    aisle_location = models.CharField(max_length=120, blank=True, default="")
    barcode = models.CharField(max_length=80, blank=True, default="")
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("name", "id")
        indexes = [
            models.Index(fields=["company", "category", "is_active"], name="op_gprod_comp_cat_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "sku"],
                name="unique_grocery_product_sku_per_company",
            )
        ]

    def __str__(self):
        return f"{self.sku} — {self.name} ({self.stock_qty} {self.unit})"


class GroceryCustomer(models.Model):
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="grocery_customers",
        db_index=True,
    )
    customer_code = models.CharField(max_length=40)
    full_name = models.CharField(max_length=255)
    phone = models.CharField(max_length=50, db_index=True)
    area_sector = models.CharField(max_length=120, blank=True, default="")
    delivery_address = models.TextField(blank=True, default="")
    loyalty_points = models.IntegerField(default=0)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=["company", "phone"], name="op_gcus_comp_phone_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "customer_code"],
                name="unique_grocery_customer_code_per_company",
            )
        ]

    def __str__(self):
        return f"{self.customer_code} — {self.full_name}"


class GroceryOrder(models.Model):
    TYPE_POS_WALKIN = "pos_walkin"
    TYPE_DELIVERY = "delivery"
    TYPE_PICKUP = "pickup"
    ORDER_TYPE_CHOICES = [
        (TYPE_POS_WALKIN, "POS Walk-in"),
        (TYPE_DELIVERY, "Home Delivery"),
        (TYPE_PICKUP, "Mart Pickup"),
    ]

    SOURCE_POS = "pos"
    SOURCE_WHATSAPP = "whatsapp"
    SOURCE_WEB_AGENT = "web_agent"
    SOURCE_DASHBOARD = "dashboard"
    SOURCE_CHOICES = [
        (SOURCE_POS, "POS Counter"),
        (SOURCE_WHATSAPP, "WhatsApp AI"),
        (SOURCE_WEB_AGENT, "Web Voice AI"),
        (SOURCE_DASHBOARD, "Dashboard"),
    ]

    SLOT_EXPRESS = "express"
    SLOT_MORNING = "morning"
    SLOT_AFTERNOON = "afternoon"
    SLOT_EVENING = "evening"
    SLOT_WALKIN = "walkin"
    DELIVERY_SLOT_CHOICES = [
        (SLOT_EXPRESS, "Express (45 min)"),
        (SLOT_MORNING, "Morning (9 AM - 12 PM)"),
        (SLOT_AFTERNOON, "Afternoon (12 PM - 5 PM)"),
        (SLOT_EVENING, "Evening (5 PM - 10 PM)"),
        (SLOT_WALKIN, "Walk-in / Counter"),
    ]

    PAY_CASH = "cash"
    PAY_CARD = "card"
    PAY_ONLINE = "online"
    PAY_COD = "cod"
    PAY_CREDIT = "credit"
    PAYMENT_METHOD_CHOICES = [
        (PAY_CASH, "Cash"),
        (PAY_CARD, "Card"),
        (PAY_ONLINE, "Online Transfer"),
        (PAY_COD, "Cash on Delivery"),
        (PAY_CREDIT, "Credit / Khata"),
    ]

    PAY_STATUS_UNPAID = "unpaid"
    PAY_STATUS_PARTIAL = "partial"
    PAY_STATUS_PAID = "paid"
    PAY_STATUS_REFUNDED = "refunded"
    PAYMENT_STATUS_CHOICES = [
        (PAY_STATUS_UNPAID, "Unpaid"),
        (PAY_STATUS_PARTIAL, "Partial"),
        (PAY_STATUS_PAID, "Paid"),
        (PAY_STATUS_REFUNDED, "Refunded"),
    ]

    STATUS_PENDING = "pending"
    STATUS_CONFIRMED = "confirmed"
    STATUS_PACKING = "packing"
    STATUS_OUT_FOR_DELIVERY = "out_for_delivery"
    STATUS_DELIVERED = "delivered"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_CONFIRMED, "Confirmed"),
        (STATUS_PACKING, "Packing"),
        (STATUS_OUT_FOR_DELIVERY, "Out for Delivery"),
        (STATUS_DELIVERED, "Delivered"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="grocery_orders",
        db_index=True,
    )
    order_number = models.CharField(max_length=40)
    customer = models.ForeignKey(
        GroceryCustomer,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="orders",
    )
    customer_name = models.CharField(max_length=255)
    customer_phone = models.CharField(max_length=50, blank=True, default="")
    order_type = models.CharField(max_length=20, choices=ORDER_TYPE_CHOICES, default=TYPE_POS_WALKIN)
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default=SOURCE_POS)
    delivery_slot = models.CharField(max_length=20, choices=DELIVERY_SLOT_CHOICES, default=SLOT_WALKIN)
    delivery_address = models.TextField(blank=True, default="")
    subtotal = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    discount_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    delivery_fee = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD_CHOICES, default=PAY_CASH)
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS_CHOICES, default=PAY_STATUS_PAID, db_index=True)
    status = models.CharField(max_length=24, choices=STATUS_CHOICES, default=STATUS_PENDING, db_index=True)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=["company", "status", "created_at"], name="op_gord_comp_st_dt_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "order_number"],
                name="unique_grocery_order_num_per_company",
            )
        ]

    def __str__(self):
        return f"{self.order_number} — {self.customer_name} ({self.status})"


class GroceryOrderItem(models.Model):
    order = models.ForeignKey(
        GroceryOrder,
        on_delete=models.CASCADE,
        related_name="items",
    )
    product = models.ForeignKey(
        GroceryProduct,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="order_items",
    )
    item_name = models.CharField(max_length=255)
    unit = models.CharField(max_length=20, default="piece")
    quantity = models.DecimalField(max_digits=12, decimal_places=3, default=Decimal("1.000"))
    unit_price = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    cost_price = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))
    line_total = models.DecimalField(max_digits=12, decimal_places=2, default=Decimal("0.00"))

    def __str__(self):
        return f"{self.quantity} {self.unit} x {self.item_name} ({self.order.order_number})"


# ============================================================================
# External Integrations: Google Sheets Live Auto-Sync & Department Webhooks
# ============================================================================


class GoogleSheetConnection(models.Model):
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="google_sheet_connections",
        db_index=True,
    )
    name = models.CharField(max_length=160)
    webhook_url = models.URLField(max_length=1000)
    orders_sheet_name = models.CharField(max_length=120, default="LiveOrders")
    customers_sheet_name = models.CharField(max_length=120, default="CustomerRecords")
    sync_orders = models.BooleanField(default=True)
    sync_customers = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    last_synced_at = models.DateTimeField(null=True, blank=True)
    last_error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=["company", "is_active"], name="op_gsheet_comp_act_idx"),
        ]

    def __str__(self):
        return f"{self.name} ({self.company_id})"


class DepartmentWebhook(models.Model):
    DEFAULT_EVENTS = ["order.created", "order.updated", "customer.upserted"]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="department_webhooks",
        db_index=True,
    )
    name = models.CharField(max_length=160)
    department = models.CharField(max_length=64, default="all", db_index=True)
    target_url = models.URLField(max_length=1000)
    signing_secret = models.CharField(max_length=128, blank=True, default="")
    event_types = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True)
    last_triggered_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=["company", "is_active", "department"], name="op_dwhook_comp_act_dept_idx"),
        ]

    def save(self, *args, **kwargs):
        if not self.signing_secret:
            self.signing_secret = f"whsec_{secrets.token_hex(24)}"
        if not self.event_types:
            self.event_types = list(self.DEFAULT_EVENTS)
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.name} [{self.department}] ({self.company_id})"


class IntegrationDeliveryLog(models.Model):
    TYPE_GOOGLE_SHEET = "google_sheet"
    TYPE_WEBHOOK = "webhook"
    TYPE_CHOICES = [
        (TYPE_GOOGLE_SHEET, "Google Sheet"),
        (TYPE_WEBHOOK, "Webhook"),
    ]

    STATUS_SUCCESS = "success"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = [
        (STATUS_SUCCESS, "Success"),
        (STATUS_FAILED, "Failed"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="integration_delivery_logs",
        db_index=True,
    )
    integration_type = models.CharField(max_length=32, choices=TYPE_CHOICES, db_index=True)
    target_id = models.PositiveIntegerField(null=True, blank=True)
    target_name = models.CharField(max_length=160)
    department = models.CharField(max_length=64, blank=True, default="")
    event_type = models.CharField(max_length=64, db_index=True)
    target_url = models.CharField(max_length=1000)
    payload_json = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, db_index=True)
    http_status = models.IntegerField(null=True, blank=True)
    duration_ms = models.IntegerField(default=0)
    response_snippet = models.TextField(blank=True, default="")
    error_message = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(
                fields=["company", "integration_type", "status", "-created_at"],
                name="op_intlog_comp_tp_st_dt_idx",
            ),
        ]

    def __str__(self):
        return f"[{self.integration_type}] {self.target_name} {self.event_type} ({self.status})"


class DispatchTicket(models.Model):
    """
    Zero-Wait Cross-Department Dispatch ticket linking orders, appointments,
    or walk-in customer requests across Kitchen, Pharmacy, Counter, Reception, Delivery, etc.
    """

    PRIORITY_NORMAL = "normal"
    PRIORITY_URGENT = "urgent"
    PRIORITY_CHOICES = [
        (PRIORITY_NORMAL, "Normal"),
        (PRIORITY_URGENT, "Urgent"),
    ]

    STATUS_PENDING = "pending"
    STATUS_PREPARING = "preparing"
    STATUS_READY_FOR_PICKUP = "ready_for_pickup"
    STATUS_COLLECTED = "collected"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_PREPARING, "Preparing"),
        (STATUS_READY_FOR_PICKUP, "Ready for Pickup"),
        (STATUS_COLLECTED, "Collected"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    DEPARTMENT_CHOICES = [
        ("kitchen", "Kitchen"),
        ("pharmacy", "Pharmacy"),
        ("counter", "Counter"),
        ("reception", "Reception"),
        ("delivery", "Delivery"),
        ("lab", "Lab"),
        ("billing", "Billing"),
        ("warehouse", "Warehouse"),
        ("other", "Other"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="dispatch_tickets",
        db_index=True,
    )
    ticket_code = models.CharField(max_length=32, db_index=True)
    source_department = models.CharField(max_length=64, default="counter")
    target_department = models.CharField(max_length=64, db_index=True)

    order = models.ForeignKey(
        "operations.Order",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dispatch_tickets",
    )
    appointment = models.ForeignKey(
        "operations.Appointment",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dispatch_tickets",
    )
    customer = models.ForeignKey(
        "operations.Customer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="dispatch_tickets",
    )
    reference_code = models.CharField(max_length=64, blank=True, default="")

    customer_name = models.CharField(max_length=150, blank=True, default="")
    customer_phone = models.CharField(max_length=40, blank=True, default="")
    items_summary = models.TextField(blank=True, default="")
    items_json = models.JSONField(default=list, blank=True)
    notes = models.TextField(blank=True, default="")

    priority = models.CharField(
        max_length=20,
        choices=PRIORITY_CHOICES,
        default=PRIORITY_NORMAL,
        db_index=True,
    )
    status = models.CharField(
        max_length=24,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        db_index=True,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_dispatch_tickets",
    )
    assigned_to = models.CharField(max_length=120, blank=True, default="")

    ready_at = models.DateTimeField(null=True, blank=True)
    collected_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "-id")
        constraints = [
            models.UniqueConstraint(
                fields=["company", "ticket_code"],
                name="uniq_dispatch_ticket_code_per_company",
            )
        ]
        indexes = [
            models.Index(
                fields=["company", "status", "-created_at"],
                name="op_dsp_comp_st_dt_idx",
            ),
            models.Index(
                fields=["company", "target_department", "status"],
                name="op_dsp_comp_dept_st_idx",
            ),
        ]

    def __str__(self):
        return f"{self.ticket_code} ({self.source_department} -> {self.target_department} | {self.status})"


class CustomerCRMProfile(models.Model):
    """
    Modular CRM Add-On profile linked to a Company (and optionally an operations Customer),
    tracking VIP segmentation, custom tags, internal notes, and contact recency.
    """

    SEGMENT_REGULAR = "regular"
    SEGMENT_VIP = "vip"
    SEGMENT_WHOLESALE = "wholesale"
    SEGMENT_AT_RISK = "at_risk"
    SEGMENT_CHOICES = [
        (SEGMENT_REGULAR, "Regular"),
        (SEGMENT_VIP, "VIP"),
        (SEGMENT_WHOLESALE, "Wholesale"),
        (SEGMENT_AT_RISK, "At Risk"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="crm_profiles",
        db_index=True,
    )
    customer = models.ForeignKey(
        "operations.Customer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="crm_profiles",
    )
    customer_name = models.CharField(max_length=160, blank=True, default="")
    customer_phone = models.CharField(max_length=40, db_index=True)
    customer_email = models.EmailField(blank=True, default="")
    segment = models.CharField(
        max_length=24,
        choices=SEGMENT_CHOICES,
        default=SEGMENT_REGULAR,
        db_index=True,
    )
    tags = models.JSONField(default=list, blank=True)
    internal_notes = models.TextField(blank=True, default="")
    last_contacted_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at", "-id")
        constraints = [
            models.UniqueConstraint(
                fields=["company", "customer_phone"],
                name="uniq_crm_profile_phone_per_company",
            )
        ]
        indexes = [
            models.Index(fields=["company", "segment"], name="op_crm_comp_seg_idx"),
        ]

    def __str__(self):
        return f"{self.customer_name or self.customer_phone} [{self.segment}]"


class CustomerFollowUp(models.Model):
    """
    CRM follow-up reminders & tasks linked to a customer / CRM profile.
    """

    STATUS_PENDING = "pending"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"
    STATUS_CHOICES = [
        (STATUS_PENDING, "Pending"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_CANCELLED, "Cancelled"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="crm_followups",
        db_index=True,
    )
    customer = models.ForeignKey(
        "operations.Customer",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="crm_followups",
    )
    crm_profile = models.ForeignKey(
        "operations.CustomerCRMProfile",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="followups",
    )
    customer_name = models.CharField(max_length=160, blank=True, default="")
    customer_phone = models.CharField(max_length=40, blank=True, default="", db_index=True)
    title = models.CharField(max_length=200)
    notes = models.TextField(blank=True, default="")
    due_at = models.DateTimeField(db_index=True)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING,
        db_index=True,
    )
    assigned_to = models.CharField(max_length=120, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="created_crm_followups",
    )
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("status", "due_at", "-id")
        indexes = [
            models.Index(fields=["company", "status", "due_at"], name="op_fu_comp_st_due_idx"),
        ]

    def __str__(self):
        return f"{self.title} ({self.status})"


class StaffShift(models.Model):
    """
    Modular EMS Staff Shift Roster & Check-In/Out attendance record.
    """

    STATUS_SCHEDULED = "scheduled"
    STATUS_ACTIVE = "active"
    STATUS_COMPLETED = "completed"
    STATUS_MISSED = "missed"
    STATUS_CHOICES = [
        (STATUS_SCHEDULED, "Scheduled"),
        (STATUS_ACTIVE, "Active"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_MISSED, "Missed"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="staff_shifts",
        db_index=True,
    )
    staff_user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="ems_shifts",
    )
    staff_name = models.CharField(max_length=150)
    department = models.CharField(max_length=64, default="counter", db_index=True)
    role_label = models.CharField(max_length=80, blank=True, default="")
    shift_date = models.DateField(db_index=True)
    start_time = models.TimeField()
    end_time = models.TimeField()
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_SCHEDULED,
        db_index=True,
    )
    checked_in_at = models.DateTimeField(null=True, blank=True)
    checked_out_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-shift_date", "start_time", "-id")
        indexes = [
            models.Index(fields=["company", "shift_date", "status"], name="op_shf_comp_dt_st_idx"),
        ]

    def __str__(self):
        return f"{self.staff_name} ({self.department} {self.shift_date} | {self.status})"


class DeveloperAPIKey(models.Model):
    """
    SuperAdmin-issued scoped Developer API Key for two-way client software integrations.
    Stores ONLY the SHA-256 hash of `rk_live_...` tokens; raw keys are never persisted.
    """

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="developer_api_keys",
        db_index=True,
    )
    name = models.CharField(max_length=120)
    key_prefix = models.CharField(max_length=20, db_index=True)
    key_hash = models.CharField(max_length=64, unique=True, db_index=True)
    scopes = models.JSONField(default=list, blank=True)
    is_active = models.BooleanField(default=True, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="issued_developer_api_keys",
    )
    last_used_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=["company", "is_active"], name="op_apikey_comp_act_idx"),
        ]

    def __str__(self):
        return f"{self.name} ({self.key_prefix}... | {'active' if self.is_active else 'revoked'})"


def _enterprise_doc_upload_to(instance, filename):
    base = os.path.basename(str(filename or "document.txt"))
    safe_base = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("_") or "document"
    cid = getattr(instance, "company_id", None) or "shared"
    return f"enterprise_docs/{cid}/{uuid.uuid4().hex}_{safe_base}"


class EnterpriseDocument(models.Model):
    """
    Strictly tenant-scoped Enterprise Document Vault asset (UK/USA Large Clients only).
    Supports .pdf, .docx, .csv, and .txt files stored under MEDIA_ROOT/enterprise_docs/<company_id>/.
    """

    CATEGORY_SOP = "sop"
    CATEGORY_CONTRACT = "contract"
    CATEGORY_FINANCIAL = "financial"
    CATEGORY_CATALOG = "catalog"
    CATEGORY_POLICY = "policy"
    CATEGORY_OTHER = "other"
    CATEGORY_CHOICES = [
        (CATEGORY_SOP, "SOP / Operations Manual"),
        (CATEGORY_CONTRACT, "Contract / SLA"),
        (CATEGORY_FINANCIAL, "Financial / Pricing Sheet"),
        (CATEGORY_CATALOG, "Catalog / Inventory Spec"),
        (CATEGORY_POLICY, "Company Policy / Compliance"),
        (CATEGORY_OTHER, "Other"),
    ]

    STATUS_READY = "ready"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = [
        (STATUS_READY, "Ready"),
        (STATUS_FAILED, "Failed"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="enterprise_documents",
        db_index=True,
    )
    title = models.CharField(max_length=220)
    category = models.CharField(
        max_length=32,
        choices=CATEGORY_CHOICES,
        default=CATEGORY_OTHER,
        db_index=True,
    )
    file = models.FileField(upload_to=_enterprise_doc_upload_to)
    file_type = models.CharField(max_length=20, blank=True, default="")
    file_size = models.PositiveIntegerField(default=0)
    extracted_text = models.TextField(blank=True, default="")
    chunk_count = models.PositiveIntegerField(default=0)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_READY,
        db_index=True,
    )
    error_message = models.TextField(blank=True, default="")
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="uploaded_enterprise_documents",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=["company", "category", "status"], name="op_edoc_comp_cat_idx"),
        ]

    def __str__(self):
        return f"{self.title} ({self.category} | {self.status})"


class EnterpriseDocumentChunk(models.Model):
    """
    Overlapping ~800-1000 character chunk of an EnterpriseDocument for fast tenant-isolated retrieval.
    """

    document = models.ForeignKey(
        EnterpriseDocument,
        on_delete=models.CASCADE,
        related_name="chunks",
    )
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="enterprise_document_chunks",
        db_index=True,
    )
    chunk_index = models.PositiveIntegerField(default=0)
    content = models.TextField()
    metadata = models.JSONField(default=dict, blank=True)

    class Meta:
        ordering = ("document_id", "chunk_index", "id")
        indexes = [
            models.Index(fields=["company", "document"], name="op_echk_comp_doc_idx"),
        ]

    def __str__(self):
        return f"Doc {self.document_id} Chunk #{self.chunk_index}"


class EnterpriseCopilotSession(models.Model):
    """
    Persistent research conversation thread for a UK/USA Large Client company.
    """

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="enterprise_copilot_sessions",
        db_index=True,
    )
    title = models.CharField(max_length=200, default="New Research Session")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="enterprise_copilot_sessions",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True, db_index=True)

    class Meta:
        ordering = ("-updated_at", "-id")
        indexes = [
            models.Index(fields=["company", "updated_at"], name="op_ecses_comp_upd_idx"),
        ]

    def __str__(self):
        return f"{self.title} (Company {self.company_id})"


class EnterpriseCopilotMessage(models.Model):
    """
    Individual user prompt or assistant research answer with grounded citations & proposed actions.
    """

    ROLE_USER = "user"
    ROLE_ASSISTANT = "assistant"
    ROLE_CHOICES = [
        (ROLE_USER, "User"),
        (ROLE_ASSISTANT, "Assistant"),
    ]

    session = models.ForeignKey(
        EnterpriseCopilotSession,
        on_delete=models.CASCADE,
        related_name="messages",
    )
    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="enterprise_copilot_messages",
        db_index=True,
    )
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_USER)
    content = models.TextField()
    citations = models.JSONField(default=list, blank=True)
    proposed_actions = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ("created_at", "id")
        indexes = [
            models.Index(fields=["session", "created_at"], name="op_ecmsg_ses_dt_idx"),
        ]

    def __str__(self):
        return f"[{self.role}] Session {self.session_id}"


class EnterpriseCopilotActionLog(models.Model):
    """
    Guarded Action Execution & Audit Log for approved Enterprise Copilot actions.
    Actions begin in `proposed` status and only mutate business records after explicit owner approval.
    """

    STATUS_PROPOSED = "proposed"
    STATUS_EXECUTED = "executed"
    STATUS_REJECTED = "rejected"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = [
        (STATUS_PROPOSED, "Proposed"),
        (STATUS_EXECUTED, "Executed"),
        (STATUS_REJECTED, "Rejected"),
        (STATUS_FAILED, "Failed"),
    ]

    company = models.ForeignKey(
        "companies.Company",
        on_delete=models.CASCADE,
        related_name="enterprise_copilot_actions",
        db_index=True,
    )
    session = models.ForeignKey(
        EnterpriseCopilotSession,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="actions",
    )
    action_type = models.CharField(max_length=64, db_index=True)
    title = models.CharField(max_length=220, blank=True, default="")
    rationale = models.TextField(blank=True, default="")
    payload = models.JSONField(default=dict, blank=True)
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PROPOSED,
        db_index=True,
    )
    result_summary = models.TextField(blank=True, default="")
    executed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="executed_enterprise_copilot_actions",
    )
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at", "-id")
        indexes = [
            models.Index(fields=["company", "status", "created_at"], name="op_ecact_comp_st_idx"),
        ]

    def __str__(self):
        return f"{self.action_type} [{self.status}] (Company {self.company_id})"


