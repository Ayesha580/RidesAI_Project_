"""
Clinic Vertical DRF Views (Strictly Multi-Tenant Isolated).
Phases 1–3:
- Doctors & Schedules, Services & Procedures, Auto-Linked Patients & Live Token Queue
- Patients 360 EMR, Digital Prescriptions (C/F) & Clinic Billing/Invoices
- Bird's-Eye Daily Ledger Dashboard & Separate Historical Analytics Reports
"""

from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Max, Q, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from companies.models import Company
from operations.models import (
    ClinicAppointment,
    ClinicDoctor,
    ClinicInvoice,
    ClinicInvoiceItem,
    ClinicPatient,
    ClinicPrescription,
    ClinicService,
)


def _normalize_phone_digits(phone: str) -> str:
    digits = "".join(ch for ch in str(phone or "") if ch.isdigit())
    return digits[-10:] if len(digits) >= 10 else digits


def _parse_date(val):
    if not val:
        return None
    if hasattr(val, "year"):
        return val
    try:
        return datetime.strptime(str(val).strip()[:10], "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def _parse_time(val):
    if not val:
        return None
    if isinstance(val, time):
        return val
    raw = str(val).strip()
    for fmt in ("%H:%M:%S", "%H:%M", "%I:%M %p", "%I:%M%p"):
        try:
            return datetime.strptime(raw.upper(), fmt).time()
        except ValueError:
            continue
    return None


def _next_clinic_patient_code(company) -> str:
    existing = ClinicPatient.objects.filter(company=company).values_list("patient_code", flat=True)
    max_num = 1000
    for code in existing:
        raw = str(code or "").strip().upper()
        if raw.startswith("CLN-"):
            tail = raw[4:]
            if tail.isdigit():
                max_num = max(max_num, int(tail))
    return f"CLN-{max_num + 1}"


def _format_time_12h(t: time) -> str:
    if not t:
        return ""
    hr = t.hour
    ampm = "PM" if hr >= 12 else "AM"
    hr12 = hr % 12 or 12
    return f"{hr12:02d}:{t.minute:02d} {ampm}"


def _time_to_minutes(t: time) -> int:
    return (t.hour * 60) + t.minute


def _normalize_name_key(name: str) -> str:
    return " ".join(str(name or "").strip().lower().split())


class ClinicSlotError(ValueError):
    """Structured scheduling validation error carrying working hours & nearest valid slots."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "slot_unavailable",
        working_hours: str = "",
        suggested_slots: list = None,
        next_working_date: str = "",
    ):
        super().__init__(message)
        self.message = message
        self.code = code
        self.working_hours = working_hours or ""
        self.suggested_slots = suggested_slots or []
        self.next_working_date = next_working_date or ""

    def to_dict(self) -> dict:
        return {
            "detail": self.message,
            "error": self.message,
            "code": self.code,
            "working_hours": self.working_hours,
            "suggested_slots": self.suggested_slots,
            "next_working_date": self.next_working_date,
        }


def get_doctor_slot_schedule(company, doctor: ClinicDoctor, target_date=None) -> dict:
    """
    Deterministic per-doctor discrete slot generator.
    Validates weekday against doctor.available_days, generates [start_time, end_time - slot_duration]
    slots, and marks any slot colliding with active non-cancelled appointments as unavailable.
    """
    dt = _parse_date(target_date) or timezone.localdate()
    avail_days = [str(d).strip()[:3].lower() for d in (doctor.available_days or []) if str(d).strip()]
    weekday_code = dt.strftime("%a").lower()
    is_working_day = (not avail_days) or (weekday_code in avail_days)

    next_working_date = ""
    if not is_working_day:
        for offset in range(1, 15):
            cand = dt + timedelta(days=offset)
            if cand.strftime("%a").lower() in avail_days:
                next_working_date = cand.isoformat()
                break

    slot_mins = max(5, int(doctor.slot_duration_minutes or 15))

    active_appts = list(
        ClinicAppointment.objects.filter(
            company=company,
            doctor=doctor,
            appointment_date=dt,
        )
        .exclude(status__in=[ClinicAppointment.STATUS_CANCELLED, ClinicAppointment.STATUS_NO_SHOW])
        .only("id", "appointment_time", "token_number", "patient_name")
    )
    booked_minutes = sorted(
        _time_to_minutes(a.appointment_time) for a in active_appts if a.appointment_time is not None
    )

    has_configured_hours = bool(doctor.start_time and doctor.end_time and doctor.end_time > doctor.start_time)
    working_hours = (
        f"{_format_time_12h(doctor.start_time)} - {_format_time_12h(doctor.end_time)}"
        if has_configured_hours
        else ""
    )

    slots = []
    if is_working_day and has_configured_hours:
        cur_dt = datetime.combine(dt, doctor.start_time)
        end_dt = datetime.combine(dt, doctor.end_time)
        step = timedelta(minutes=slot_mins)
        while cur_dt + step <= end_dt:
            t_obj = cur_dt.time()
            s_min = _time_to_minutes(t_obj)
            is_booked = any(abs(s_min - b_min) < slot_mins for b_min in booked_minutes)
            slots.append({
                "time": t_obj.strftime("%H:%M"),
                "label": _format_time_12h(t_obj),
                "available": not is_booked,
            })
            cur_dt += step

    available_slots = [s for s in slots if s["available"]]
    booked_slots = [s for s in slots if not s["available"]]

    return {
        "doctor_id": doctor.id,
        "doctor_name": doctor.full_name,
        "date": dt.isoformat(),
        "weekday": dt.strftime("%a"),
        "is_working_day": is_working_day,
        "next_working_date": next_working_date,
        "has_configured_hours": has_configured_hours,
        "working_hours": working_hours,
        "start_time": doctor.start_time.strftime("%H:%M") if doctor.start_time else "",
        "end_time": doctor.end_time.strftime("%H:%M") if doctor.end_time else "",
        "slot_duration_minutes": slot_mins,
        "slots": slots,
        "available_slots": available_slots,
        "booked_slots": booked_slots,
    }


def get_nearest_available_slots(schedule: dict, requested_time=None, limit: int = 4) -> list:
    """Returns up to `limit` available slots ordered by proximity to `requested_time` (or earliest)."""
    avail = schedule.get("available_slots") or []
    if not avail:
        return []
    parsed_req = _parse_time(requested_time) if requested_time else None
    if not parsed_req:
        return [{"time": s["time"], "label": s["label"]} for s in avail[:limit]]

    req_min = _time_to_minutes(parsed_req)

    def _dist(slot_item):
        t = _parse_time(slot_item["time"])
        s_min = _time_to_minutes(t) if t else 0
        return (abs(s_min - req_min), s_min)

    ordered = sorted(avail, key=_dist)
    return [{"time": s["time"], "label": s["label"]} for s in ordered[:limit]]


def find_or_create_clinic_patient(
    *,
    company,
    full_name: str,
    phone: str,
    gender: str = "",
    age=None,
    blood_group: str = "",
    allergies: str = "",
    medical_history: str = "",
):
    """
    Family-safe ClinicPatient lookup:
    Matches an existing record ONLY when BOTH normalized phone AND normalized full_name match.
    If the same phone books for a different family member, creates a separate ClinicPatient + CLN-XXXX.
    """
    clean_phone = str(phone or "").strip()[:50]
    clean_name = str(full_name or "").strip()[:255]
    if not company or not clean_phone:
        return None

    norm_phone = _normalize_phone_digits(clean_phone)
    norm_name = _normalize_name_key(clean_name)

    existing = None
    candidates = ClinicPatient.objects.filter(company=company).only("id", "phone", "full_name")
    for p in candidates:
        p_phone = _normalize_phone_digits(p.phone)
        if p_phone == norm_phone and (not norm_name or _normalize_name_key(p.full_name) == norm_name):
            existing = ClinicPatient.objects.get(pk=p.pk)
            break

    if existing:
        update_fields = []
        if gender and not existing.gender:
            existing.gender = str(gender).strip()[:20]
            update_fields.append("gender")
        if age not in (None, "") and existing.age is None:
            try:
                existing.age = max(0, int(age))
                update_fields.append("age")
            except (TypeError, ValueError):
                pass
        if blood_group and not existing.blood_group:
            existing.blood_group = str(blood_group).strip()[:12]
            update_fields.append("blood_group")
        if update_fields:
            update_fields.append("updated_at")
            existing.save(update_fields=update_fields)
        return existing

    if not clean_name:
        clean_name = "Clinic Patient"

    parsed_age = None
    if age not in (None, ""):
        try:
            parsed_age = max(0, int(age))
        except (TypeError, ValueError):
            parsed_age = None

    return ClinicPatient.objects.create(
        company=company,
        patient_code=_next_clinic_patient_code(company),
        full_name=clean_name,
        phone=clean_phone,
        gender=str(gender or "").strip()[:20],
        age=parsed_age,
        blood_group=str(blood_group or "").strip()[:12],
        allergies=str(allergies or "").strip(),
        medical_history=str(medical_history or "").strip(),
    )


def create_clinic_appointment_atomic(
    *,
    company,
    doctor: ClinicDoctor,
    patient_name: str,
    patient_phone: str = "",
    service: ClinicService = None,
    appointment_date=None,
    appointment_time=None,
    visit_type: str = ClinicAppointment.VISIT_NEW,
    source: str = ClinicAppointment.SRC_RECEPTION,
    fee=None,
    payment_status: str = ClinicAppointment.PAYMENT_UNPAID,
    notes: str = "",
    status: str = ClinicAppointment.STATUS_SCHEDULED,
) -> ClinicAppointment:
    """
    Atomically books a ClinicAppointment inside transaction.atomic():
    - Locks Company & ClinicDoctor rows cleanly (PostgreSQL 16 FOR UPDATE safe).
    - Hard-enforces working days, working hours, and zero double-booking on (company, doctor, date, time).
    - Auto-assigns earliest available slot when `appointment_time` is omitted and doctor has configured hours.
    - Family-safe: creates separate ClinicPatient per distinct patient name even on shared phones.
    """
    clean_name = str(patient_name or "").strip()
    if not clean_name:
        raise ValueError("Patient name is required.")

    target_date = _parse_date(appointment_date) or timezone.localdate()
    parsed_time = _parse_time(appointment_time) if appointment_time else None

    valid_visits = {c[0] for c in ClinicAppointment.VISIT_TYPE_CHOICES}
    vtype = visit_type if visit_type in valid_visits else ClinicAppointment.VISIT_NEW

    valid_sources = {c[0] for c in ClinicAppointment.SOURCE_CHOICES}
    src = source if source in valid_sources else ClinicAppointment.SRC_RECEPTION

    valid_statuses = {c[0] for c in ClinicAppointment.STATUS_CHOICES}
    st = status if status in valid_statuses else ClinicAppointment.STATUS_SCHEDULED

    valid_pay = {c[0] for c in ClinicAppointment.PAYMENT_STATUS_CHOICES}
    pstatus = payment_status if payment_status in valid_pay else ClinicAppointment.PAYMENT_UNPAID

    if fee not in (None, ""):
        try:
            computed_fee = max(Decimal("0.00"), Decimal(str(fee)).quantize(Decimal("0.01")))
        except Exception:
            computed_fee = doctor.consultation_fee or Decimal("0.00")
    elif service is not None:
        computed_fee = service.price or Decimal("0.00")
    elif vtype == ClinicAppointment.VISIT_FOLLOW_UP:
        computed_fee = doctor.follow_up_fee or Decimal("0.00")
    else:
        computed_fee = doctor.consultation_fee or Decimal("0.00")

    with transaction.atomic():
        Company.objects.select_for_update().get(pk=company.pk)
        ClinicDoctor.objects.select_for_update().get(pk=doctor.pk)

        schedule = get_doctor_slot_schedule(company, doctor, target_date)
        if not schedule["is_working_day"]:
            next_hint = (
                f" Next available working date is {schedule['next_working_date']}."
                if schedule["next_working_date"]
                else ""
            )
            raise ClinicSlotError(
                f"{doctor.full_name} is off on {schedule['weekday']} ({schedule['date']}).{next_hint}",
                code="off_day",
                working_hours=schedule["working_hours"],
                next_working_date=schedule["next_working_date"],
                suggested_slots=[],
            )

        slot_mins = schedule["slot_duration_minutes"]
        if schedule["has_configured_hours"]:
            avail_list = schedule["available_slots"]
            if parsed_time is None:
                if not avail_list:
                    raise ClinicSlotError(
                        f"{doctor.full_name} has no available slots left on {target_date.isoformat()}.",
                        code="fully_booked",
                        working_hours=schedule["working_hours"],
                        suggested_slots=[],
                    )
                parsed_time = _parse_time(avail_list[0]["time"])
            else:
                last_valid = _parse_time(schedule["slots"][-1]["time"]) if schedule["slots"] else None
                if (
                    parsed_time < doctor.start_time
                    or parsed_time >= doctor.end_time
                    or (last_valid and parsed_time > last_valid)
                ):
                    nearest = get_nearest_available_slots(schedule, parsed_time, limit=4)
                    raise ClinicSlotError(
                        f"{_format_time_12h(parsed_time)} is outside {doctor.full_name}'s working hours ({schedule['working_hours']}).",
                        code="outside_hours",
                        working_hours=schedule["working_hours"],
                        suggested_slots=nearest,
                    )

                req_min = _time_to_minutes(parsed_time)
                active_times = (
                    ClinicAppointment.objects.filter(
                        company=company,
                        doctor=doctor,
                        appointment_date=target_date,
                        appointment_time__isnull=False,
                    )
                    .exclude(status__in=[ClinicAppointment.STATUS_CANCELLED, ClinicAppointment.STATUS_NO_SHOW])
                    .values_list("appointment_time", flat=True)
                )
                if any(abs(req_min - _time_to_minutes(bt)) < slot_mins for bt in active_times):
                    nearest = get_nearest_available_slots(schedule, parsed_time, limit=4)
                    raise ClinicSlotError(
                        f"{_format_time_12h(parsed_time)} is already booked for {doctor.full_name} on {target_date.isoformat()}.",
                        code="slot_booked",
                        working_hours=schedule["working_hours"],
                        suggested_slots=nearest,
                    )
        elif parsed_time is not None:
            exists_same_time = (
                ClinicAppointment.objects.filter(
                    company=company,
                    doctor=doctor,
                    appointment_date=target_date,
                    appointment_time=parsed_time,
                )
                .exclude(status__in=[ClinicAppointment.STATUS_CANCELLED, ClinicAppointment.STATUS_NO_SHOW])
                .exists()
            )
            if exists_same_time:
                raise ClinicSlotError(
                    f"{_format_time_12h(parsed_time)} is already booked for {doctor.full_name} on {target_date.isoformat()}.",
                    code="slot_booked",
                    working_hours=schedule["working_hours"],
                    suggested_slots=[],
                )

        patient = None
        if str(patient_phone or "").strip():
            patient = find_or_create_clinic_patient(
                company=company,
                full_name=clean_name,
                phone=patient_phone,
            )

        agg = ClinicAppointment.objects.filter(
            company=company,
            doctor=doctor,
            appointment_date=target_date,
        ).aggregate(max_tok=Max("token_number"))
        next_token = int(agg.get("max_tok") or 0) + 1

        appt = ClinicAppointment.objects.create(
            company=company,
            doctor=doctor,
            patient=patient,
            service=service,
            patient_name=clean_name[:255],
            patient_phone=str(patient_phone or "").strip()[:50],
            appointment_date=target_date,
            appointment_time=parsed_time,
            token_number=next_token,
            visit_type=vtype,
            source=src,
            status=st,
            fee=computed_fee,
            payment_status=pstatus,
            notes=str(notes or "").strip(),
        )

    return ClinicAppointment.objects.select_related("doctor", "patient", "service").get(pk=appt.pk)


def _serialize_doctor(doc: ClinicDoctor) -> dict:
    return {
        "id": doc.id,
        "full_name": doc.full_name,
        "specialization": doc.specialization or "",
        "qualification": doc.qualification or "",
        "consultation_fee": float(doc.consultation_fee or 0),
        "follow_up_fee": float(doc.follow_up_fee or 0),
        "room_number": doc.room_number or "",
        "available_days": doc.available_days if isinstance(doc.available_days, list) else [],
        "start_time": doc.start_time.strftime("%H:%M") if doc.start_time else "",
        "end_time": doc.end_time.strftime("%H:%M") if doc.end_time else "",
        "slot_duration_minutes": int(doc.slot_duration_minutes or 15),
        "phone": doc.phone or "",
        "is_active": bool(doc.is_active),
        "created_at": doc.created_at.isoformat() if doc.created_at else None,
    }


def _serialize_service(srv: ClinicService) -> dict:
    return {
        "id": srv.id,
        "name": srv.name,
        "category": srv.category,
        "category_label": srv.get_category_display(),
        "price": float(srv.price or 0),
        "duration_minutes": int(srv.duration_minutes or 15),
        "is_active": bool(srv.is_active),
        "created_at": srv.created_at.isoformat() if srv.created_at else None,
    }


def _serialize_appointment(a: ClinicAppointment) -> dict:
    return {
        "id": a.id,
        "doctor_id": a.doctor_id,
        "doctor_name": a.doctor.full_name if a.doctor else "",
        "doctor_specialization": a.doctor.specialization if a.doctor else "",
        "doctor_room": a.doctor.room_number if a.doctor else "",
        "patient_id": a.patient_id,
        "patient_code": a.patient.patient_code if a.patient else "",
        "service_id": a.service_id,
        "service_name": a.service.name if a.service else "",
        "patient_name": a.patient_name,
        "patient_phone": a.patient_phone or "",
        "appointment_date": a.appointment_date.isoformat() if a.appointment_date else None,
        "appointment_time": a.appointment_time.strftime("%H:%M") if a.appointment_time else "",
        "token_number": int(a.token_number or 1),
        "visit_type": a.visit_type,
        "visit_type_label": a.get_visit_type_display(),
        "source": a.source,
        "source_label": a.get_source_display(),
        "status": a.status,
        "status_label": a.get_status_display(),
        "fee": float(a.fee or 0),
        "payment_status": a.payment_status,
        "notes": a.notes or "",
        "created_at": a.created_at.isoformat() if a.created_at else None,
        "updated_at": a.updated_at.isoformat() if a.updated_at else None,
    }


class ClinicBaseAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def _get_company(self, request):
        return getattr(request.user, "company", None)


class ClinicDoctorsAPIView(ClinicBaseAPIView):
    """GET / POST /api/operations/clinic/doctors/"""

    def get(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        qs = ClinicDoctor.objects.filter(company=company)
        active_only = str(request.query_params.get("active_only") or "").strip().lower()
        if active_only in ("1", "true", "yes"):
            qs = qs.filter(is_active=True)

        spec = str(request.query_params.get("specialization") or "").strip()
        if spec and spec.lower() != "all":
            qs = qs.filter(specialization__icontains=spec)

        search = str(request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(full_name__icontains=search)
                | Q(specialization__icontains=search)
                | Q(qualification__icontains=search)
                | Q(room_number__icontains=search)
            )

        docs = list(qs.order_by("full_name", "id"))
        return Response({"count": len(docs), "results": [_serialize_doctor(d) for d in docs]}, status=200)

    def post(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        full_name = str(request.data.get("full_name") or "").strip()
        if not full_name:
            return Response({"full_name": "Doctor full name is required."}, status=400)

        try:
            consult_fee = Decimal(str(request.data.get("consultation_fee") or "1500"))
        except Exception:
            consult_fee = Decimal("1500.00")
        try:
            follow_fee = Decimal(str(request.data.get("follow_up_fee") or "800"))
        except Exception:
            follow_fee = Decimal("800.00")
        try:
            slot_mins = max(5, min(120, int(request.data.get("slot_duration_minutes") or 15)))
        except (TypeError, ValueError):
            slot_mins = 15

        days = request.data.get("available_days")
        if not isinstance(days, list):
            days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]

        doc = ClinicDoctor.objects.create(
            company=company,
            full_name=full_name[:255],
            specialization=str(request.data.get("specialization") or "General Physician").strip()[:160],
            qualification=str(request.data.get("qualification") or "").strip()[:255],
            consultation_fee=max(Decimal("0.00"), consult_fee),
            follow_up_fee=max(Decimal("0.00"), follow_fee),
            room_number=str(request.data.get("room_number") or "").strip()[:50],
            available_days=[str(d).strip()[:12] for d in days if str(d).strip()],
            start_time=_parse_time(request.data.get("start_time")),
            end_time=_parse_time(request.data.get("end_time")),
            slot_duration_minutes=slot_mins,
            phone=str(request.data.get("phone") or "").strip()[:50],
            is_active=bool(request.data.get("is_active", True)),
        )
        return Response(_serialize_doctor(doc), status=201)


class ClinicDoctorDetailAPIView(ClinicBaseAPIView):
    """GET / PATCH / DELETE /api/operations/clinic/doctors/<pk>/"""

    def get(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        doc = get_object_or_404(ClinicDoctor, pk=pk, company=company)
        return Response(_serialize_doctor(doc), status=200)

    def patch(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        doc = get_object_or_404(ClinicDoctor, pk=pk, company=company)

        for field in ("full_name", "specialization", "qualification", "room_number", "phone"):
            if field in request.data:
                setattr(doc, field, str(request.data[field] or "").strip())
        if "consultation_fee" in request.data and request.data["consultation_fee"] not in (None, ""):
            try:
                doc.consultation_fee = max(Decimal("0.00"), Decimal(str(request.data["consultation_fee"])))
            except Exception:
                pass
        if "follow_up_fee" in request.data and request.data["follow_up_fee"] not in (None, ""):
            try:
                doc.follow_up_fee = max(Decimal("0.00"), Decimal(str(request.data["follow_up_fee"])))
            except Exception:
                pass
        if "slot_duration_minutes" in request.data and request.data["slot_duration_minutes"] not in (None, ""):
            try:
                doc.slot_duration_minutes = max(5, min(120, int(request.data["slot_duration_minutes"])))
            except (TypeError, ValueError):
                pass
        if "available_days" in request.data and isinstance(request.data["available_days"], list):
            doc.available_days = [str(d).strip()[:12] for d in request.data["available_days"] if str(d).strip()]
        if "start_time" in request.data:
            doc.start_time = _parse_time(request.data["start_time"])
        if "end_time" in request.data:
            doc.end_time = _parse_time(request.data["end_time"])
        if "is_active" in request.data:
            doc.is_active = bool(request.data["is_active"])

        doc.save()
        return Response(_serialize_doctor(doc), status=200)

    def delete(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        doc = get_object_or_404(ClinicDoctor, pk=pk, company=company)
        if doc.appointments.exists():
            doc.is_active = False
            doc.save(update_fields=["is_active"])
            return Response({"detail": "Doctor has appointments and was marked inactive.", "is_active": False}, status=200)
        doc.delete()
        return Response(status=204)


class ClinicDoctorSlotsAPIView(ClinicBaseAPIView):
    """GET /api/operations/clinic/doctors/<pk>/slots/?date=YYYY-MM-DD"""

    def get(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        doctor = get_object_or_404(ClinicDoctor, pk=pk, company=company)
        target_date = _parse_date(request.query_params.get("date")) or timezone.localdate()
        return Response(get_doctor_slot_schedule(company, doctor, target_date), status=200)


class ClinicServicesAPIView(ClinicBaseAPIView):
    """GET / POST /api/operations/clinic/services/"""

    def get(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        qs = ClinicService.objects.filter(company=company)
        active_only = str(request.query_params.get("active_only") or "").strip().lower()
        if active_only in ("1", "true", "yes"):
            qs = qs.filter(is_active=True)

        cat = str(request.query_params.get("category") or "").strip().lower()
        if cat and cat != "all":
            qs = qs.filter(category=cat)

        search = str(request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(name__icontains=search)

        items = list(qs.order_by("category", "name"))
        return Response({"count": len(items), "results": [_serialize_service(s) for s in items]}, status=200)

    def post(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        name = str(request.data.get("name") or "").strip()
        if not name:
            return Response({"name": "Service name is required."}, status=400)

        cat = str(request.data.get("category") or ClinicService.CAT_CONSULTATION).strip().lower()
        if cat not in {c[0] for c in ClinicService.CATEGORY_CHOICES}:
            cat = ClinicService.CAT_OTHER

        try:
            price = max(Decimal("0.00"), Decimal(str(request.data.get("price") or "0")))
        except Exception:
            price = Decimal("0.00")
        try:
            duration = max(5, min(240, int(request.data.get("duration_minutes") or 15)))
        except (TypeError, ValueError):
            duration = 15

        srv = ClinicService.objects.create(
            company=company,
            name=name[:200],
            category=cat,
            price=price,
            duration_minutes=duration,
            is_active=bool(request.data.get("is_active", True)),
        )
        return Response(_serialize_service(srv), status=201)


class ClinicServiceDetailAPIView(ClinicBaseAPIView):
    """GET / PATCH / DELETE /api/operations/clinic/services/<pk>/"""

    def get(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        srv = get_object_or_404(ClinicService, pk=pk, company=company)
        return Response(_serialize_service(srv), status=200)

    def patch(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        srv = get_object_or_404(ClinicService, pk=pk, company=company)

        if "name" in request.data and str(request.data["name"] or "").strip():
            srv.name = str(request.data["name"]).strip()[:200]
        if "category" in request.data:
            cat = str(request.data["category"] or "").strip().lower()
            if cat in {c[0] for c in ClinicService.CATEGORY_CHOICES}:
                srv.category = cat
        if "price" in request.data and request.data["price"] not in (None, ""):
            try:
                srv.price = max(Decimal("0.00"), Decimal(str(request.data["price"])))
            except Exception:
                pass
        if "duration_minutes" in request.data and request.data["duration_minutes"] not in (None, ""):
            try:
                srv.duration_minutes = max(5, min(240, int(request.data["duration_minutes"])))
            except (TypeError, ValueError):
                pass
        if "is_active" in request.data:
            srv.is_active = bool(request.data["is_active"])

        srv.save()
        return Response(_serialize_service(srv), status=200)

    def delete(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        srv = get_object_or_404(ClinicService, pk=pk, company=company)
        srv.delete()
        return Response(status=204)


class ClinicAppointmentsAPIView(ClinicBaseAPIView):
    """GET / POST /api/operations/clinic/appointments/"""

    def get(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        qs = ClinicAppointment.objects.filter(company=company).select_related("doctor", "patient", "service")

        date_str = str(request.query_params.get("date") or "").strip()
        if date_str and date_str.lower() != "all":
            parsed_dt = _parse_date(date_str)
            if parsed_dt:
                qs = qs.filter(appointment_date=parsed_dt)

        doc_id = request.query_params.get("doctor_id")
        if doc_id and str(doc_id).lower() != "all":
            qs = qs.filter(doctor_id=doc_id)

        st = str(request.query_params.get("status") or "").strip().lower()
        if st and st != "all":
            qs = qs.filter(status=st)

        search = str(request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(patient_name__icontains=search)
                | Q(patient_phone__icontains=search)
                | Q(doctor__full_name__icontains=search)
                | Q(patient__patient_code__icontains=search)
            )

        appts = list(qs.order_by("appointment_date", "token_number", "id")[:250])

        summary = {
            "total": len(appts),
            "scheduled": sum(1 for a in appts if a.status == ClinicAppointment.STATUS_SCHEDULED),
            "checked_in": sum(1 for a in appts if a.status == ClinicAppointment.STATUS_CHECKED_IN),
            "in_consultation": sum(1 for a in appts if a.status == ClinicAppointment.STATUS_IN_CONSULTATION),
            "completed": sum(1 for a in appts if a.status == ClinicAppointment.STATUS_COMPLETED),
        }

        return Response({
            "count": len(appts),
            "summary": summary,
            "results": [_serialize_appointment(a) for a in appts],
        }, status=200)

    def post(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        doc_id = request.data.get("doctor_id") or request.data.get("doctor")
        doctor = ClinicDoctor.objects.filter(company=company, pk=doc_id).first()
        if not doctor:
            return Response({"doctor_id": "Doctor not found in your clinic."}, status=404)

        service = None
        srv_id = request.data.get("service_id") or request.data.get("service")
        if srv_id:
            service = ClinicService.objects.filter(company=company, pk=srv_id).first()
            if not service:
                return Response({"service_id": "Service not found in your clinic."}, status=404)

        try:
            appt = create_clinic_appointment_atomic(
                company=company,
                doctor=doctor,
                patient_name=request.data.get("patient_name") or "",
                patient_phone=request.data.get("patient_phone") or "",
                service=service,
                appointment_date=request.data.get("appointment_date"),
                appointment_time=request.data.get("appointment_time"),
                visit_type=str(request.data.get("visit_type") or ClinicAppointment.VISIT_NEW).strip().lower(),
                source=str(request.data.get("source") or ClinicAppointment.SRC_RECEPTION).strip().lower(),
                fee=request.data.get("fee"),
                payment_status=str(request.data.get("payment_status") or ClinicAppointment.PAYMENT_UNPAID).strip().lower(),
                notes=request.data.get("notes") or "",
                status=str(request.data.get("status") or ClinicAppointment.STATUS_SCHEDULED).strip().lower(),
            )
        except ClinicSlotError as se:
            return Response(se.to_dict(), status=400)
        except ValueError as ve:
            return Response({"detail": str(ve)}, status=400)

        return Response(_serialize_appointment(appt), status=201)


class ClinicAppointmentDetailAPIView(ClinicBaseAPIView):
    """GET / PATCH / DELETE /api/operations/clinic/appointments/<pk>/"""

    def get(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        appt = get_object_or_404(
            ClinicAppointment.objects.select_related("doctor", "patient", "service"),
            pk=pk,
            company=company,
        )
        return Response(_serialize_appointment(appt), status=200)

    def patch(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        appt = get_object_or_404(ClinicAppointment, pk=pk, company=company)

        if "status" in request.data:
            st = str(request.data["status"] or "").strip().lower()
            if st not in {c[0] for c in ClinicAppointment.STATUS_CHOICES}:
                return Response({"status": "Invalid appointment status."}, status=400)
            appt.status = st
        if "payment_status" in request.data:
            ps = str(request.data["payment_status"] or "").strip().lower()
            if ps in {c[0] for c in ClinicAppointment.PAYMENT_STATUS_CHOICES}:
                appt.payment_status = ps
        if "fee" in request.data and request.data["fee"] not in (None, ""):
            try:
                appt.fee = max(Decimal("0.00"), Decimal(str(request.data["fee"])))
            except Exception:
                pass
        if "appointment_time" in request.data:
            appt.appointment_time = _parse_time(request.data["appointment_time"])
        if "notes" in request.data:
            appt.notes = str(request.data["notes"] or "").strip()
        if "doctor_id" in request.data and request.data["doctor_id"]:
            new_doc = ClinicDoctor.objects.filter(company=company, pk=request.data["doctor_id"]).first()
            if not new_doc:
                return Response({"doctor_id": "Doctor not found in your clinic."}, status=404)
            appt.doctor = new_doc
        if "service_id" in request.data:
            sid = request.data["service_id"]
            if sid in (None, ""):
                appt.service = None
            else:
                new_srv = ClinicService.objects.filter(company=company, pk=sid).first()
                if not new_srv:
                    return Response({"service_id": "Service not found in your clinic."}, status=404)
                appt.service = new_srv

        appt.save()
        appt = ClinicAppointment.objects.select_related("doctor", "patient", "service").get(pk=appt.pk)
        return Response(_serialize_appointment(appt), status=200)

    def delete(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        appt = get_object_or_404(ClinicAppointment, pk=pk, company=company)
        appt.delete()
        return Response(status=204)


class ClinicQueueSummaryAPIView(ClinicBaseAPIView):
    """GET /api/operations/clinic/queue-summary/?date=YYYY-MM-DD"""

    def get(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        target_date = _parse_date(request.query_params.get("date")) or timezone.localdate()

        doctors = list(ClinicDoctor.objects.filter(company=company, is_active=True).order_by("full_name", "id"))
        appts = list(
            ClinicAppointment.objects.filter(company=company, appointment_date=target_date)
            .select_related("doctor", "patient", "service")
            .order_by("token_number", "id")
        )

        active_appts = [
            a for a in appts
            if a.status not in (ClinicAppointment.STATUS_CANCELLED, ClinicAppointment.STATUS_NO_SHOW)
        ]

        kpis = {
            "total_scheduled": sum(1 for a in appts if a.status == ClinicAppointment.STATUS_SCHEDULED),
            "checked_in": sum(1 for a in appts if a.status == ClinicAppointment.STATUS_CHECKED_IN),
            "in_consultation": sum(1 for a in appts if a.status == ClinicAppointment.STATUS_IN_CONSULTATION),
            "completed": sum(1 for a in appts if a.status == ClinicAppointment.STATUS_COMPLETED),
            "total_appointments": len(active_appts),
            "today_revenue": float(sum((a.fee or Decimal("0.00")) for a in active_appts)),
            "paid_revenue": float(
                sum((a.fee or Decimal("0.00")) for a in active_appts if a.payment_status == ClinicAppointment.PAYMENT_PAID)
            ),
        }

        by_doc = {d.id: [] for d in doctors}
        for a in appts:
            if a.doctor_id in by_doc:
                by_doc[a.doctor_id].append(a)

        doctors_queue = []
        for d in doctors:
            doc_appts = by_doc.get(d.id, [])
            now_serving_obj = next(
                (a for a in doc_appts if a.status == ClinicAppointment.STATUS_IN_CONSULTATION),
                None,
            )
            waiting_list = [
                a for a in doc_appts
                if a.status in (ClinicAppointment.STATUS_CHECKED_IN, ClinicAppointment.STATUS_SCHEDULED)
            ]
            next_checked_in = [a for a in doc_appts if a.status == ClinicAppointment.STATUS_CHECKED_IN]
            next_token_obj = next_checked_in[0] if next_checked_in else (waiting_list[0] if waiting_list else None)
            completed_count = sum(1 for a in doc_appts if a.status == ClinicAppointment.STATUS_COMPLETED)

            doctors_queue.append({
                "doctor_id": d.id,
                "doctor_name": d.full_name,
                "specialization": d.specialization or "",
                "room_number": d.room_number or "",
                "consultation_fee": float(d.consultation_fee or 0),
                "now_serving": _serialize_appointment(now_serving_obj) if now_serving_obj else None,
                "next_token": _serialize_appointment(next_token_obj) if next_token_obj else None,
                "waiting_count": len(waiting_list),
                "completed_count": completed_count,
                "appointments": [_serialize_appointment(a) for a in doc_appts],
            })

        return Response({
            "date": target_date.isoformat(),
            "kpis": kpis,
            "doctors_queue": doctors_queue,
        }, status=200)


# ============================================================================
# Clinic Phase 2: Patients 360 EMR, Prescriptions (C/F) & Billing/Invoices
# ============================================================================

def _next_clinic_rx_number(company) -> str:
    existing = ClinicPrescription.objects.filter(company=company).values_list("rx_number", flat=True)
    max_num = 1000
    for code in existing:
        raw = str(code or "").strip().upper()
        if raw.startswith("CRX-"):
            tail = raw[4:]
            if tail.isdigit():
                max_num = max(max_num, int(tail))
    return f"CRX-{max_num + 1}"


def _next_clinic_invoice_number(company) -> str:
    existing = ClinicInvoice.objects.filter(company=company).values_list("invoice_number", flat=True)
    max_num = 1000
    for code in existing:
        raw = str(code or "").strip().upper()
        if raw.startswith("CINV-"):
            tail = raw[5:]
            if tail.isdigit():
                max_num = max(max_num, int(tail))
    return f"CINV-{max_num + 1}"


def _normalize_vitals(raw_vitals) -> dict:
    v = raw_vitals if isinstance(raw_vitals, dict) else {}
    unit = str(v.get("temp_unit") or "F").strip().upper()
    if unit not in ("C", "F"):
        unit = "F"
    return {
        "bp": str(v.get("bp") or "").strip(),
        "pulse": str(v.get("pulse") or "").strip(),
        "temp": str(v.get("temp") or "").strip(),
        "temp_unit": unit,
        "weight": str(v.get("weight") or "").strip(),
        "spo2": str(v.get("spo2") or "").strip(),
    }


def _normalize_medications(raw_meds) -> list:
    if not isinstance(raw_meds, list):
        return []
    out = []
    for m in raw_meds:
        if not isinstance(m, dict):
            continue
        name = str(m.get("name") or "").strip()
        if not name:
            continue
        out.append({
            "name": name,
            "dosage": str(m.get("dosage") or "").strip(),
            "frequency": str(m.get("frequency") or "").strip(),
            "duration": str(m.get("duration") or "").strip(),
            "instructions": str(m.get("instructions") or "").strip(),
        })
    return out


def _serialize_patient(
    p: ClinicPatient,
    visits_count: int = None,
    total_billed: float = None,
    pending_balance: float = None,
) -> dict:
    if total_billed is None or pending_balance is None:
        invs = list(p.invoices.all())
        tb = sum((inv.total_amount or Decimal("0.00")) for inv in invs)
        tp = sum((inv.amount_paid or Decimal("0.00")) for inv in invs)
        total_billed = float(tb)
        pending_balance = float(max(Decimal("0.00"), tb - tp))
    return {
        "id": p.id,
        "patient_code": p.patient_code,
        "full_name": p.full_name,
        "phone": p.phone,
        "gender": p.gender or "",
        "age": p.age,
        "blood_group": p.blood_group or "",
        "allergies": p.allergies or "",
        "medical_history": p.medical_history or "",
        "visits_count": visits_count if visits_count is not None else p.appointments.count(),
        "total_billed": round(float(total_billed), 2),
        "pending_balance": round(float(pending_balance), 2),
        "created_at": p.created_at.isoformat() if p.created_at else None,
        "updated_at": p.updated_at.isoformat() if p.updated_at else None,
    }


def _serialize_prescription(rx: ClinicPrescription, include_clinic_meta: bool = False) -> dict:
    data = {
        "id": rx.id,
        "rx_number": rx.rx_number,
        "patient_id": rx.patient_id,
        "patient_code": rx.patient.patient_code if rx.patient else "",
        "patient_name": rx.patient.full_name if rx.patient else "",
        "patient_phone": rx.patient.phone if rx.patient else "",
        "patient_age": rx.patient.age if rx.patient else None,
        "patient_gender": rx.patient.gender if rx.patient else "",
        "doctor_id": rx.doctor_id,
        "doctor_name": rx.doctor.full_name if rx.doctor else "",
        "doctor_specialization": rx.doctor.specialization if rx.doctor else "",
        "doctor_qualification": rx.doctor.qualification if rx.doctor else "",
        "appointment_id": rx.appointment_id,
        "chief_complaint": rx.chief_complaint or "",
        "diagnosis": rx.diagnosis or "",
        "vitals": _normalize_vitals(rx.vitals),
        "medications": _normalize_medications(rx.medications),
        "advice": rx.advice or "",
        "follow_up_date": rx.follow_up_date.isoformat() if rx.follow_up_date else None,
        "created_at": rx.created_at.isoformat() if rx.created_at else None,
        "updated_at": rx.updated_at.isoformat() if rx.updated_at else None,
    }
    if include_clinic_meta and rx.company:
        data["clinic"] = {
            "name": rx.company.name,
            "phone": getattr(rx.company, "phone", "") or getattr(rx.company, "agent_support_phone", "") or "",
            "address": getattr(rx.company, "address", "") or "",
        }
    return data


def _serialize_invoice(inv: ClinicInvoice, include_clinic_meta: bool = False) -> dict:
    items = [
        {
            "id": it.id,
            "service_id": it.service_id,
            "description": it.description,
            "quantity": int(it.quantity or 0),
            "unit_price": float(it.unit_price or 0),
            "line_total": float(it.line_total or 0),
        }
        for it in inv.items.all()
    ]
    bal = max(Decimal("0.00"), (inv.total_amount or Decimal("0.00")) - (inv.amount_paid or Decimal("0.00")))
    data = {
        "id": inv.id,
        "invoice_number": inv.invoice_number,
        "patient_id": inv.patient_id,
        "patient_code": inv.patient.patient_code if inv.patient else "",
        "patient_name": inv.patient.full_name if inv.patient else "",
        "patient_phone": inv.patient.phone if inv.patient else "",
        "appointment_id": inv.appointment_id,
        "subtotal": float(inv.subtotal or 0),
        "discount": float(inv.discount or 0),
        "total_amount": float(inv.total_amount or 0),
        "amount_paid": float(inv.amount_paid or 0),
        "balance_due": float(bal.quantize(Decimal("0.01"))),
        "payment_status": inv.payment_status,
        "payment_status_label": inv.get_payment_status_display(),
        "payment_method": inv.payment_method,
        "payment_method_label": inv.get_payment_method_display(),
        "notes": inv.notes or "",
        "items": items,
        "items_count": len(items),
        "created_at": inv.created_at.isoformat() if inv.created_at else None,
        "updated_at": inv.updated_at.isoformat() if inv.updated_at else None,
    }
    if include_clinic_meta and inv.company:
        data["clinic"] = {
            "name": inv.company.name,
            "phone": getattr(inv.company, "phone", "") or getattr(inv.company, "agent_support_phone", "") or "",
            "address": getattr(inv.company, "address", "") or "",
        }
    return data


class ClinicPatientsAPIView(ClinicBaseAPIView):
    """GET / POST /api/operations/clinic/patients/"""

    def get(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        qs = ClinicPatient.objects.filter(company=company).prefetch_related("appointments", "invoices")
        search = str(request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(full_name__icontains=search)
                | Q(phone__icontains=search)
                | Q(patient_code__icontains=search)
            )
        items = list(qs.order_by("-created_at", "full_name")[:250])
        results = []
        for p in items:
            appts = list(p.appointments.all())
            invs = list(p.invoices.all())
            tb = sum((i.total_amount or Decimal("0.00")) for i in invs)
            tp = sum((i.amount_paid or Decimal("0.00")) for i in invs)
            results.append(
                _serialize_patient(
                    p,
                    visits_count=len(appts),
                    total_billed=float(tb),
                    pending_balance=float(max(Decimal("0.00"), tb - tp)),
                )
            )
        return Response({"count": len(results), "results": results}, status=200)

    def post(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        full_name = str(request.data.get("full_name") or "").strip()
        phone = str(request.data.get("phone") or "").strip()
        if not full_name:
            return Response({"full_name": "Patient full name is required."}, status=400)
        if not phone:
            return Response({"phone": "Phone number is required."}, status=400)

        age_val = request.data.get("age")
        parsed_age = None
        if age_val not in (None, ""):
            try:
                parsed_age = max(0, int(age_val))
            except (TypeError, ValueError):
                parsed_age = None

        with transaction.atomic():
            Company.objects.select_for_update().get(pk=company.pk)
            p = ClinicPatient.objects.create(
                company=company,
                patient_code=_next_clinic_patient_code(company),
                full_name=full_name[:255],
                phone=phone[:50],
                gender=str(request.data.get("gender") or "").strip()[:20],
                age=parsed_age,
                blood_group=str(request.data.get("blood_group") or "").strip()[:12],
                allergies=str(request.data.get("allergies") or "").strip(),
                medical_history=str(request.data.get("medical_history") or "").strip(),
            )
        return Response(_serialize_patient(p, visits_count=0, total_billed=0.0, pending_balance=0.0), status=201)


class ClinicPatientDetailAPIView(ClinicBaseAPIView):
    """GET / PATCH / DELETE /api/operations/clinic/patients/<pk>/ (Patient 360)"""

    def get(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        p = get_object_or_404(ClinicPatient, pk=pk, company=company)
        appts = list(
            ClinicAppointment.objects.filter(company=company, patient=p)
            .select_related("doctor", "patient", "service")
            .order_by("-appointment_date", "-token_number")[:50]
        )
        prescriptions = list(
            ClinicPrescription.objects.filter(company=company, patient=p)
            .select_related("patient", "doctor", "company")
            .order_by("-created_at")[:50]
        )
        invoices = list(
            ClinicInvoice.objects.filter(company=company, patient=p)
            .select_related("patient", "company")
            .prefetch_related("items")
            .order_by("-created_at")[:50]
        )

        total_billed = sum((i.total_amount or Decimal("0.00")) for i in invoices)
        total_paid = sum((i.amount_paid or Decimal("0.00")) for i in invoices)
        pending_balance = max(Decimal("0.00"), total_billed - total_paid)

        payload = _serialize_patient(
            p,
            visits_count=len(appts),
            total_billed=float(total_billed),
            pending_balance=float(pending_balance),
        )
        payload["total_paid"] = float(total_paid)
        payload["appointments"] = [_serialize_appointment(a) for a in appts]
        payload["prescriptions"] = [_serialize_prescription(rx, include_clinic_meta=True) for rx in prescriptions]
        payload["invoices"] = [_serialize_invoice(inv, include_clinic_meta=True) for inv in invoices]
        return Response(payload, status=200)

    def patch(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        p = get_object_or_404(ClinicPatient, pk=pk, company=company)

        for field in ("full_name", "phone", "gender", "blood_group", "allergies", "medical_history"):
            if field in request.data:
                setattr(p, field, str(request.data[field] or "").strip())
        if "age" in request.data:
            if request.data["age"] in (None, ""):
                p.age = None
            else:
                try:
                    p.age = max(0, int(request.data["age"]))
                except (TypeError, ValueError):
                    pass
        p.save()
        return Response(_serialize_patient(p), status=200)

    def delete(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        p = get_object_or_404(ClinicPatient, pk=pk, company=company)
        p.delete()
        return Response(status=204)


class ClinicPrescriptionsAPIView(ClinicBaseAPIView):
    """GET / POST /api/operations/clinic/prescriptions/"""

    def get(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        qs = ClinicPrescription.objects.filter(company=company).select_related("patient", "doctor", "company")

        pat_id = request.query_params.get("patient_id")
        if pat_id and str(pat_id).lower() != "all":
            qs = qs.filter(patient_id=pat_id)

        doc_id = request.query_params.get("doctor_id")
        if doc_id and str(doc_id).lower() != "all":
            qs = qs.filter(doctor_id=doc_id)

        appt_id = request.query_params.get("appointment_id")
        if appt_id:
            qs = qs.filter(appointment_id=appt_id)

        search = str(request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(rx_number__icontains=search)
                | Q(patient__full_name__icontains=search)
                | Q(patient__patient_code__icontains=search)
                | Q(diagnosis__icontains=search)
                | Q(chief_complaint__icontains=search)
            )

        items = list(qs.order_by("-created_at", "-id")[:200])
        return Response({
            "count": len(items),
            "results": [_serialize_prescription(rx, include_clinic_meta=True) for rx in items],
        }, status=200)

    def post(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        appt = None
        appt_id = request.data.get("appointment_id") or request.data.get("appointment")
        if appt_id:
            appt = ClinicAppointment.objects.filter(company=company, pk=appt_id).select_related("patient", "doctor").first()
            if not appt:
                return Response({"appointment_id": "Appointment not found in your clinic."}, status=404)

        pat_id = request.data.get("patient_id") or request.data.get("patient") or (appt.patient_id if appt else None)
        patient = ClinicPatient.objects.filter(company=company, pk=pat_id).first() if pat_id else None
        if not patient:
            return Response({"patient_id": "Patient is required and must belong to your clinic."}, status=404 if pat_id else 400)

        doc_id = request.data.get("doctor_id") or request.data.get("doctor") or (appt.doctor_id if appt else None)
        doctor = ClinicDoctor.objects.filter(company=company, pk=doc_id).first() if doc_id else None

        with transaction.atomic():
            Company.objects.select_for_update().get(pk=company.pk)
            rx = ClinicPrescription.objects.create(
                company=company,
                rx_number=_next_clinic_rx_number(company),
                patient=patient,
                doctor=doctor,
                appointment=appt,
                chief_complaint=str(request.data.get("chief_complaint") or "").strip(),
                diagnosis=str(request.data.get("diagnosis") or "").strip(),
                vitals=_normalize_vitals(request.data.get("vitals")),
                medications=_normalize_medications(request.data.get("medications")),
                advice=str(request.data.get("advice") or "").strip(),
                follow_up_date=_parse_date(request.data.get("follow_up_date")),
            )

        rx = ClinicPrescription.objects.select_related("patient", "doctor", "company").get(pk=rx.pk)
        return Response(_serialize_prescription(rx, include_clinic_meta=True), status=201)


class ClinicPrescriptionDetailAPIView(ClinicBaseAPIView):
    """GET / PATCH / DELETE /api/operations/clinic/prescriptions/<pk>/"""

    def get(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        rx = get_object_or_404(
            ClinicPrescription.objects.select_related("patient", "doctor", "company"),
            pk=pk,
            company=company,
        )
        return Response(_serialize_prescription(rx, include_clinic_meta=True), status=200)

    def patch(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        rx = get_object_or_404(ClinicPrescription, pk=pk, company=company)

        for field in ("chief_complaint", "diagnosis", "advice"):
            if field in request.data:
                setattr(rx, field, str(request.data[field] or "").strip())
        if "vitals" in request.data:
            rx.vitals = _normalize_vitals(request.data["vitals"])
        if "medications" in request.data:
            rx.medications = _normalize_medications(request.data["medications"])
        if "follow_up_date" in request.data:
            rx.follow_up_date = _parse_date(request.data["follow_up_date"])
        rx.save()

        rx = ClinicPrescription.objects.select_related("patient", "doctor", "company").get(pk=rx.pk)
        return Response(_serialize_prescription(rx, include_clinic_meta=True), status=200)

    def delete(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        rx = get_object_or_404(ClinicPrescription, pk=pk, company=company)
        rx.delete()
        return Response(status=204)


class ClinicInvoicesAPIView(ClinicBaseAPIView):
    """GET / POST /api/operations/clinic/invoices/"""

    def get(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        qs = (
            ClinicInvoice.objects.filter(company=company)
            .select_related("patient", "company")
            .prefetch_related("items")
        )

        pat_id = request.query_params.get("patient_id")
        if pat_id and str(pat_id).lower() != "all":
            qs = qs.filter(patient_id=pat_id)

        pstatus = str(request.query_params.get("payment_status") or "").strip().lower()
        if pstatus and pstatus != "all":
            qs = qs.filter(payment_status=pstatus)

        search = str(request.query_params.get("search") or "").strip()
        if search:
            qs = qs.filter(
                Q(invoice_number__icontains=search)
                | Q(patient__full_name__icontains=search)
                | Q(patient__patient_code__icontains=search)
                | Q(patient__phone__icontains=search)
            )

        invoices = list(qs.order_by("-created_at", "-id")[:250])

        all_invs = ClinicInvoice.objects.filter(company=company).aggregate(
            billed=Sum("total_amount"),
            collected=Sum("amount_paid"),
        )
        total_billed = all_invs.get("billed") or Decimal("0.00")
        total_collected = all_invs.get("collected") or Decimal("0.00")
        pending_dues = max(Decimal("0.00"), total_billed - total_collected)

        return Response({
            "count": len(invoices),
            "summary": {
                "total_billed": float(total_billed.quantize(Decimal("0.01"))),
                "total_collected": float(total_collected.quantize(Decimal("0.01"))),
                "pending_dues": float(pending_dues.quantize(Decimal("0.01"))),
                "invoice_count": ClinicInvoice.objects.filter(company=company).count(),
            },
            "results": [_serialize_invoice(inv, include_clinic_meta=True) for inv in invoices],
        }, status=200)

    def post(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        appt = None
        appt_id = request.data.get("appointment_id") or request.data.get("appointment")
        if appt_id:
            appt = ClinicAppointment.objects.filter(company=company, pk=appt_id).select_related("patient").first()
            if not appt:
                return Response({"appointment_id": "Appointment not found in your clinic."}, status=404)

        pat_id = request.data.get("patient_id") or request.data.get("patient") or (appt.patient_id if appt else None)
        patient = ClinicPatient.objects.filter(company=company, pk=pat_id).first() if pat_id else None
        if not patient:
            return Response({"patient_id": "Patient is required and must belong to your clinic."}, status=404 if pat_id else 400)

        items_payload = request.data.get("items") or []
        if not isinstance(items_payload, list) or len(items_payload) == 0:
            return Response({"items": "At least one invoice item is required."}, status=400)

        try:
            discount = max(Decimal("0.00"), Decimal(str(request.data.get("discount") or "0")))
        except Exception:
            discount = Decimal("0.00")

        pmethod = str(request.data.get("payment_method") or ClinicInvoice.METHOD_CASH).strip().lower()
        if pmethod not in {c[0] for c in ClinicInvoice.PAYMENT_METHOD_CHOICES}:
            pmethod = ClinicInvoice.METHOD_CASH

        requested_status = str(request.data.get("payment_status") or "").strip().lower()

        resolved_items = []
        subtotal = Decimal("0.00")
        for row in items_payload:
            if not isinstance(row, dict):
                continue
            srv = None
            sid = row.get("service_id") or row.get("service")
            if sid:
                srv = ClinicService.objects.filter(company=company, pk=sid).first()
            desc = str(row.get("description") or (srv.name if srv else "")).strip()
            if not desc:
                continue
            try:
                qty = max(1, int(row.get("quantity") or 1))
            except (TypeError, ValueError):
                qty = 1
            try:
                unit_p = (
                    Decimal(str(row["unit_price"]))
                    if row.get("unit_price") not in (None, "")
                    else (srv.price if srv else Decimal("0.00"))
                )
            except Exception:
                unit_p = Decimal("0.00")
            unit_p = max(Decimal("0.00"), unit_p)
            line_tot = (unit_p * Decimal(qty)).quantize(Decimal("0.01"))
            subtotal += line_tot
            resolved_items.append((srv, desc[:255], qty, unit_p, line_tot))

        if not resolved_items:
            return Response({"items": "Valid invoice line items are required."}, status=400)

        total_amount = max(Decimal("0.00"), (subtotal - discount).quantize(Decimal("0.01")))

        raw_paid = request.data.get("amount_paid")
        if raw_paid not in (None, ""):
            try:
                amount_paid = max(Decimal("0.00"), min(total_amount, Decimal(str(raw_paid)).quantize(Decimal("0.01"))))
            except Exception:
                amount_paid = Decimal("0.00")
        elif requested_status == ClinicInvoice.PAYMENT_PAID:
            amount_paid = total_amount
        else:
            amount_paid = Decimal("0.00")

        if requested_status == ClinicInvoice.PAYMENT_PAID and amount_paid >= total_amount:
            pstatus = ClinicInvoice.PAYMENT_PAID
        elif amount_paid >= total_amount and total_amount > 0:
            pstatus = ClinicInvoice.PAYMENT_PAID
        elif amount_paid > 0:
            pstatus = ClinicInvoice.PAYMENT_PARTIAL
        elif requested_status in {c[0] for c in ClinicInvoice.PAYMENT_STATUS_CHOICES}:
            pstatus = requested_status
            if pstatus == ClinicInvoice.PAYMENT_PAID:
                amount_paid = total_amount
        else:
            pstatus = ClinicInvoice.PAYMENT_UNPAID

        with transaction.atomic():
            Company.objects.select_for_update().get(pk=company.pk)
            inv = ClinicInvoice.objects.create(
                company=company,
                invoice_number=_next_clinic_invoice_number(company),
                patient=patient,
                appointment=appt,
                subtotal=subtotal,
                discount=discount,
                total_amount=total_amount,
                amount_paid=amount_paid,
                payment_status=pstatus,
                payment_method=pmethod,
                notes=str(request.data.get("notes") or "").strip(),
            )
            for srv, desc, qty, unit_p, line_tot in resolved_items:
                ClinicInvoiceItem.objects.create(
                    invoice=inv,
                    service=srv,
                    description=desc,
                    quantity=qty,
                    unit_price=unit_p,
                    line_total=line_tot,
                )
            if pstatus == ClinicInvoice.PAYMENT_PAID and appt is not None:
                appt.payment_status = ClinicAppointment.PAYMENT_PAID
                appt.save(update_fields=["payment_status", "updated_at"])

        inv = (
            ClinicInvoice.objects.select_related("patient", "company")
            .prefetch_related("items")
            .get(pk=inv.pk)
        )
        return Response(_serialize_invoice(inv, include_clinic_meta=True), status=201)


class ClinicInvoiceDetailAPIView(ClinicBaseAPIView):
    """GET / PATCH / DELETE /api/operations/clinic/invoices/<pk>/"""

    def get(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        inv = get_object_or_404(
            ClinicInvoice.objects.select_related("patient", "company").prefetch_related("items"),
            pk=pk,
            company=company,
        )
        return Response(_serialize_invoice(inv, include_clinic_meta=True), status=200)

    def patch(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        with transaction.atomic():
            inv = get_object_or_404(ClinicInvoice.objects.select_for_update(), pk=pk, company=company)
            if "discount" in request.data and request.data["discount"] not in (None, ""):
                try:
                    inv.discount = max(Decimal("0.00"), Decimal(str(request.data["discount"])))
                    inv.total_amount = max(Decimal("0.00"), (inv.subtotal - inv.discount).quantize(Decimal("0.01")))
                except Exception:
                    pass
            if "payment_method" in request.data:
                pm = str(request.data["payment_method"] or "").strip().lower()
                if pm in {c[0] for c in ClinicInvoice.PAYMENT_METHOD_CHOICES}:
                    inv.payment_method = pm
            if "notes" in request.data:
                inv.notes = str(request.data["notes"] or "").strip()

            if "amount_paid" in request.data and request.data["amount_paid"] not in (None, ""):
                try:
                    inv.amount_paid = max(
                        Decimal("0.00"), min(inv.total_amount, Decimal(str(request.data["amount_paid"])).quantize(Decimal("0.01")))
                    )
                except Exception:
                    pass

            if "payment_status" in request.data:
                ps = str(request.data["payment_status"] or "").strip().lower()
                if ps in {c[0] for c in ClinicInvoice.PAYMENT_STATUS_CHOICES}:
                    inv.payment_status = ps
                    if ps == ClinicInvoice.PAYMENT_PAID:
                        inv.amount_paid = inv.total_amount
            elif "amount_paid" in request.data:
                if inv.amount_paid >= inv.total_amount and inv.total_amount > 0:
                    inv.payment_status = ClinicInvoice.PAYMENT_PAID
                elif inv.amount_paid > 0:
                    inv.payment_status = ClinicInvoice.PAYMENT_PARTIAL
                else:
                    inv.payment_status = ClinicInvoice.PAYMENT_UNPAID

            inv.save()

            if inv.payment_status == ClinicInvoice.PAYMENT_PAID and inv.appointment_id:
                ClinicAppointment.objects.filter(company=company, pk=inv.appointment_id).update(
                    payment_status=ClinicAppointment.PAYMENT_PAID,
                    updated_at=timezone.now(),
                )

        inv = (
            ClinicInvoice.objects.select_related("patient", "company")
            .prefetch_related("items")
            .get(pk=inv.pk)
        )
        return Response(_serialize_invoice(inv, include_clinic_meta=True), status=200)

    def delete(self, request, pk: int):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)
        inv = get_object_or_404(ClinicInvoice, pk=pk, company=company)
        inv.delete()
        return Response(status=204)


# ============================================================================
# Clinic Phase 3: Bird's-Eye Daily Ledger & Separate Historical Reports
# ============================================================================

class ClinicDashboardLedgerAPIView(ClinicBaseAPIView):
    """GET /api/operations/clinic/dashboard-ledger/?date=YYYY-MM-DD"""

    def get(self, request):
        company = self._get_company(request)
        if not company:
            return Response({"detail": "No company associated with this account."}, status=403)

        target_date = _parse_date(request.query_params.get("date")) or timezone.localdate()

        doctors = list(
            ClinicDoctor.objects.filter(company=company, is_active=True).order_by("full_name", "id")
        )
        appts = list(
            ClinicAppointment.objects.filter(company=company, appointment_date=target_date)
            .select_related("doctor", "patient", "service")
            .order_by("appointment_time", "token_number", "id")
        )
        invoices = list(
            ClinicInvoice.objects.filter(company=company)
            .filter(Q(created_at__date=target_date) | Q(appointment__appointment_date=target_date))
            .distinct()
            .select_related("patient", "appointment__doctor")
            .prefetch_related("items")
            .order_by("created_at", "id")
        )

        prescriptions_today = ClinicPrescription.objects.filter(
            company=company, created_at__date=target_date
        ).count()
        new_patients_today = ClinicPatient.objects.filter(
            company=company, created_at__date=target_date
        ).count()

        invs_by_appt = {}
        standalone_invs = []
        appt_ids_today = {a.id for a in appts}
        for inv in invoices:
            if inv.appointment_id and inv.appointment_id in appt_ids_today:
                invs_by_appt.setdefault(inv.appointment_id, []).append(inv)
            else:
                standalone_invs.append(inv)

        daily_ledger = []
        doc_rev_map = {d.id: Decimal("0.00") for d in doctors}

        for a in appts:
            linked_invs = invs_by_appt.get(a.id, [])
            time_str = (
                a.appointment_time.strftime("%H:%M")
                if a.appointment_time
                else (timezone.localtime(a.created_at).strftime("%H:%M") if a.created_at else "")
            )
            svc_label = a.service.name if a.service else a.get_visit_type_display()

            if linked_invs:
                billed = sum((i.total_amount or Decimal("0.00")) for i in linked_invs)
                paid = sum((i.amount_paid or Decimal("0.00")) for i in linked_invs)
                bal = max(Decimal("0.00"), billed - paid)
                primary_inv = linked_invs[-1]
                pmethod = primary_inv.payment_method
                if paid >= billed and billed > 0:
                    pstatus = ClinicInvoice.PAYMENT_PAID
                elif paid > 0:
                    pstatus = ClinicInvoice.PAYMENT_PARTIAL
                else:
                    pstatus = primary_inv.payment_status
                inv_id = primary_inv.id
            elif a.status in (ClinicAppointment.STATUS_CANCELLED, ClinicAppointment.STATUS_NO_SHOW):
                billed = Decimal("0.00")
                paid = Decimal("0.00")
                bal = Decimal("0.00")
                pmethod = "cash"
                pstatus = a.payment_status
                inv_id = None
            else:
                billed = a.fee or Decimal("0.00")
                paid = billed if a.payment_status == ClinicAppointment.PAYMENT_PAID else Decimal("0.00")
                bal = max(Decimal("0.00"), billed - paid)
                pmethod = "cash"
                pstatus = a.payment_status
                inv_id = None

            if a.doctor_id in doc_rev_map:
                doc_rev_map[a.doctor_id] += billed

            daily_ledger.append({
                "row_key": f"appt-{a.id}",
                "sort_time": time_str or "99:99",
                "time": time_str or "Walk-in",
                "token_number": int(a.token_number or 1),
                "patient_id": a.patient_id,
                "patient_code": a.patient.patient_code if a.patient else "",
                "patient_name": a.patient_name,
                "doctor_id": a.doctor_id,
                "doctor_name": a.doctor.full_name if a.doctor else "",
                "service_or_visit": svc_label,
                "visit_status": a.status,
                "visit_status_label": a.get_status_display(),
                "billed_amount": float(billed.quantize(Decimal("0.01"))),
                "amount_paid": float(paid.quantize(Decimal("0.01"))),
                "balance_due": float(bal.quantize(Decimal("0.01"))),
                "payment_method": pmethod,
                "payment_status": pstatus,
                "invoice_id": inv_id,
                "appointment_id": a.id,
            })

        for inv in standalone_invs:
            billed = inv.total_amount or Decimal("0.00")
            paid = inv.amount_paid or Decimal("0.00")
            bal = max(Decimal("0.00"), billed - paid)
            first_item = next(iter(inv.items.all()), None)
            svc_label = first_item.description if first_item else f"Invoice {inv.invoice_number}"
            time_str = timezone.localtime(inv.created_at).strftime("%H:%M") if inv.created_at else ""
            doc_name = ""
            if inv.appointment and inv.appointment.doctor:
                doc_name = inv.appointment.doctor.full_name

            daily_ledger.append({
                "row_key": f"inv-{inv.id}",
                "sort_time": time_str or "99:99",
                "time": time_str or "—",
                "token_number": None,
                "patient_id": inv.patient_id,
                "patient_code": inv.patient.patient_code if inv.patient else "",
                "patient_name": inv.patient.full_name if inv.patient else "",
                "doctor_id": inv.appointment.doctor_id if inv.appointment else None,
                "doctor_name": doc_name,
                "service_or_visit": svc_label,
                "visit_status": "billed",
                "visit_status_label": "Direct Bill",
                "billed_amount": float(billed.quantize(Decimal("0.01"))),
                "amount_paid": float(paid.quantize(Decimal("0.01"))),
                "balance_due": float(bal.quantize(Decimal("0.01"))),
                "payment_method": inv.payment_method,
                "payment_status": inv.payment_status,
                "invoice_id": inv.id,
                "appointment_id": inv.appointment_id,
            })

        daily_ledger.sort(key=lambda r: (r["sort_time"], r["token_number"] or 9999))
        for r in daily_ledger:
            r.pop("sort_time", None)

        total_billed = round(sum(r["billed_amount"] for r in daily_ledger), 2)
        total_collected = round(sum(r["amount_paid"] for r in daily_ledger), 2)
        total_balance_due = round(sum(r["balance_due"] for r in daily_ledger), 2)

        collection_by_method = {"cash": 0.0, "card": 0.0, "online": 0.0}
        for r in daily_ledger:
            m = r["payment_method"] if r["payment_method"] in collection_by_method else "cash"
            collection_by_method[m] = round(collection_by_method[m] + r["amount_paid"], 2)

        waiting_cnt = sum(
            1 for a in appts if a.status in (ClinicAppointment.STATUS_SCHEDULED, ClinicAppointment.STATUS_CHECKED_IN)
        )
        in_cons_cnt = sum(1 for a in appts if a.status == ClinicAppointment.STATUS_IN_CONSULTATION)
        completed_cnt = sum(1 for a in appts if a.status == ClinicAppointment.STATUS_COMPLETED)
        cancelled_cnt = sum(
            1 for a in appts if a.status in (ClinicAppointment.STATUS_CANCELLED, ClinicAppointment.STATUS_NO_SHOW)
        )

        appts_by_doc = {d.id: [] for d in doctors}
        for a in appts:
            if a.doctor_id in appts_by_doc:
                appts_by_doc[a.doctor_id].append(a)

        doctor_floor = []
        for d in doctors:
            d_appts = appts_by_doc.get(d.id, [])
            now_serv = next((a for a in d_appts if a.status == ClinicAppointment.STATUS_IN_CONSULTATION), None)
            doctor_floor.append({
                "doctor_id": d.id,
                "doctor_name": d.full_name,
                "specialization": d.specialization or "",
                "room_number": d.room_number or "",
                "now_serving_token": int(now_serv.token_number) if now_serv else None,
                "waiting_count": sum(
                    1
                    for a in d_appts
                    if a.status in (ClinicAppointment.STATUS_SCHEDULED, ClinicAppointment.STATUS_CHECKED_IN)
                ),
                "completed_count": sum(1 for a in d_appts if a.status == ClinicAppointment.STATUS_COMPLETED),
                "today_revenue": float(doc_rev_map.get(d.id, Decimal("0.00")).quantize(Decimal("0.01"))),
            })

        return Response({
            "date": target_date.isoformat(),
            "today_summary": {
                "total_appointments": len(appts) - cancelled_cnt,
                "waiting_count": waiting_cnt,
                "in_consultation_count": in_cons_cnt,
                "completed_count": completed_cnt,
                "cancelled_count": cancelled_cnt,
                "total_billed_today": total_billed,
                "total_collected_today": total_collected,
                "total_pending_today": total_balance_due,
                "collection_by_method": collection_by_method,
                "prescriptions_written_today": prescriptions_today,
                "active_doctors_count": len(doctors),
                "new_patients_today": new_patients_today,
            },
            "doctor_floor": doctor_floor,
            "daily_ledger": daily_ledger,
            "ledger_totals": {
                "total_billed": total_billed,
                "total_collected": total_collected,
                "total_balance_due": total_balance_due,
            },
        }, status=200)


class ClinicReportsAPIView(ClinicBaseAPIView):
    """GET /api/operations/clinic/reports/?period=7d|30d|90d"""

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

        appts = list(
            ClinicAppointment.objects.filter(
                company=company,
                appointment_date__gte=start_date,
                appointment_date__lte=today,
            )
            .select_related("doctor", "service")
        )
        invoices = list(
            ClinicInvoice.objects.filter(
                company=company,
                created_at__date__gte=start_date,
                created_at__date__lte=today,
            )
            .select_related("appointment__doctor")
            .prefetch_related("items__service")
        )
        total_prescriptions = ClinicPrescription.objects.filter(
            company=company,
            created_at__date__gte=start_date,
            created_at__date__lte=today,
        ).count()

        invoiced_appt_ids = {inv.appointment_id for inv in invoices if inv.appointment_id}

        daily_map = {}
        for i in range(days_count):
            d = start_date + timedelta(days=i)
            daily_map[d.isoformat()] = {
                "date": d.isoformat(),
                "label": d.strftime("%d %b"),
                "visits": 0,
                "billed": 0.0,
                "collected": 0.0,
            }

        doc_perf = {}
        booking_sources = {
            ClinicAppointment.SRC_RECEPTION: 0,
            ClinicAppointment.SRC_WHATSAPP: 0,
            ClinicAppointment.SRC_WEB_AGENT: 0,
            ClinicAppointment.SRC_DASHBOARD: 0,
        }
        valid_visits = 0
        completed_visits = 0

        def _ensure_doc(doc_obj):
            if not doc_obj:
                return None
            if doc_obj.id not in doc_perf:
                doc_perf[doc_obj.id] = {
                    "doctor_id": doc_obj.id,
                    "doctor_name": doc_obj.full_name,
                    "specialization": doc_obj.specialization or "",
                    "visits": 0,
                    "completed": 0,
                    "billed": Decimal("0.00"),
                    "collected": Decimal("0.00"),
                }
            return doc_perf[doc_obj.id]

        gross_billed = Decimal("0.00")
        total_collected = Decimal("0.00")
        payment_methods = {"cash": Decimal("0.00"), "card": Decimal("0.00"), "online": Decimal("0.00")}
        service_map = {}
        srv_cat_labels = dict(ClinicService.CATEGORY_CHOICES)

        def _add_service_row(name: str, category: str, count: int, rev: Decimal):
            key = (name or "Other").strip()
            if key not in service_map:
                service_map[key] = {
                    "service_name": key,
                    "category": srv_cat_labels.get(category, str(category or "other").title()),
                    "count": 0,
                    "revenue": Decimal("0.00"),
                }
            service_map[key]["count"] += int(count or 0)
            service_map[key]["revenue"] += rev

        for a in appts:
            if a.status in (ClinicAppointment.STATUS_CANCELLED, ClinicAppointment.STATUS_NO_SHOW):
                continue
            valid_visits += 1
            if a.status == ClinicAppointment.STATUS_COMPLETED:
                completed_visits += 1
            s_key = a.source if a.source in booking_sources else ClinicAppointment.SRC_RECEPTION
            booking_sources[s_key] += 1

            d_key = a.appointment_date.isoformat()
            if d_key in daily_map:
                daily_map[d_key]["visits"] += 1

            dp = _ensure_doc(a.doctor)
            if dp:
                dp["visits"] += 1
                if a.status == ClinicAppointment.STATUS_COMPLETED:
                    dp["completed"] += 1

            if a.id not in invoiced_appt_ids:
                fee_amt = a.fee or Decimal("0.00")
                paid_amt = fee_amt if a.payment_status == ClinicAppointment.PAYMENT_PAID else Decimal("0.00")
                gross_billed += fee_amt
                total_collected += paid_amt
                payment_methods["cash"] += paid_amt
                if d_key in daily_map:
                    daily_map[d_key]["billed"] = round(daily_map[d_key]["billed"] + float(fee_amt), 2)
                    daily_map[d_key]["collected"] = round(daily_map[d_key]["collected"] + float(paid_amt), 2)
                if dp:
                    dp["billed"] += fee_amt
                    dp["collected"] += paid_amt
                if a.service:
                    _add_service_row(a.service.name, a.service.category, 1, fee_amt)
                else:
                    _add_service_row(a.get_visit_type_display(), "consultation", 1, fee_amt)

        for inv in invoices:
            amt = inv.total_amount or Decimal("0.00")
            paid = inv.amount_paid or Decimal("0.00")
            gross_billed += amt
            total_collected += paid
            pm = inv.payment_method if inv.payment_method in payment_methods else "cash"
            payment_methods[pm] += paid

            inv_dt = timezone.localdate(inv.created_at).isoformat() if inv.created_at else today.isoformat()
            if inv_dt in daily_map:
                daily_map[inv_dt]["billed"] = round(daily_map[inv_dt]["billed"] + float(amt), 2)
                daily_map[inv_dt]["collected"] = round(daily_map[inv_dt]["collected"] + float(paid), 2)

            if inv.appointment and inv.appointment.doctor:
                dp = _ensure_doc(inv.appointment.doctor)
                if dp:
                    dp["billed"] += amt
                    dp["collected"] += paid

            for it in inv.items.all():
                cat = it.service.category if it.service else "other"
                _add_service_row(it.description, cat, it.quantity, it.line_total or Decimal("0.00"))

        pending_dues = max(Decimal("0.00"), gross_billed - total_collected)
        collection_rate_pct = (
            round(float((total_collected / gross_billed) * Decimal("100")), 1)
            if gross_billed > 0
            else 0.0
        )
        bill_denom = max(valid_visits, len(invoices))
        avg_bill_value = (gross_billed / Decimal(bill_denom)).quantize(Decimal("0.01")) if bill_denom > 0 else Decimal("0.00")

        doctor_performance = sorted(
            [
                {
                    "doctor_id": v["doctor_id"],
                    "doctor_name": v["doctor_name"],
                    "specialization": v["specialization"],
                    "visits": v["visits"],
                    "completed": v["completed"],
                    "billed": float(v["billed"].quantize(Decimal("0.01"))),
                    "collected": float(v["collected"].quantize(Decimal("0.01"))),
                }
                for v in doc_perf.values()
            ],
            key=lambda x: (-x["billed"], -x["visits"]),
        )
        service_breakdown = sorted(
            [
                {
                    "service_name": v["service_name"],
                    "category": v["category"],
                    "count": v["count"],
                    "revenue": float(v["revenue"].quantize(Decimal("0.01"))),
                }
                for v in service_map.values()
            ],
            key=lambda x: (-x["revenue"], -x["count"]),
        )[:15]

        return Response({
            "period": period,
            "start_date": start_date.isoformat(),
            "end_date": today.isoformat(),
            "financial_summary": {
                "gross_billed": float(gross_billed.quantize(Decimal("0.01"))),
                "total_collected": float(total_collected.quantize(Decimal("0.01"))),
                "pending_dues": float(pending_dues.quantize(Decimal("0.01"))),
                "collection_rate_pct": collection_rate_pct,
                "total_visits": valid_visits,
                "completed_visits": completed_visits,
                "average_bill_value": float(avg_bill_value),
                "total_prescriptions": total_prescriptions,
            },
            "daily_trend": list(daily_map.values()),
            "doctor_performance": doctor_performance,
            "service_breakdown": service_breakdown,
            "payment_methods": {k: float(v.quantize(Decimal("0.01"))) for k, v in payment_methods.items()},
            "booking_sources": booking_sources,
        }, status=200)
