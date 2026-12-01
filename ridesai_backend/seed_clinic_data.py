"""
Idempotent Demo Seeder for Clinic Vertical: CareFirst Polyclinic.
Run: python ridesai_backend/seed_clinic_data.py
"""

import os
import sys
from datetime import time, timedelta
from decimal import Decimal
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

import django

django.setup()

from django.utils import timezone
from accounts.models import User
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

DEMO_EMAIL = "owner@carefirstclinic.pk"
DEMO_USERNAME = "carefirst_owner"
DEMO_PASSWORD = "Clinic123!"
DEMO_COMPANY_NAME = "CareFirst Polyclinic"


def seed():
    today = timezone.localdate()

    company, created = Company.objects.get_or_create(
        name=DEMO_COMPANY_NAME,
        defaults={
            "business_type": "clinic",
            "status": Company.STATUS_ACTIVE,
            "payment_status": Company.PAYMENT_OK,
            "subscription_status": Company.SUBSCRIPTION_ACTIVE,
            "is_manual_override": True,
            "is_approved": True,
            "agent_enabled": True,
            "phone": "+92-300-5558800",
            "address": "Suite 12, Jail Road Medical Plaza, Lahore",
        },
    )
    if not created:
        company.business_type = "clinic"
        company.status = Company.STATUS_ACTIVE
        company.payment_status = Company.PAYMENT_OK
        company.subscription_status = Company.SUBSCRIPTION_ACTIVE
        company.is_manual_override = True
        company.is_approved = True
        company.agent_enabled = True
        company.save()

    user = User.objects.filter(email=DEMO_EMAIL).first()
    if not user:
        user = User.objects.create_user(
            username=DEMO_USERNAME,
            email=DEMO_EMAIL,
            password=DEMO_PASSWORD,
            first_name="Dr. Ayesha",
            last_name="Kamran",
            role=User.ROLE_OWNER,
            company=company,
            is_active=True,
        )
    else:
        user.company = company
        user.role = User.ROLE_OWNER
        user.is_active = True
        user.set_password(DEMO_PASSWORD)
        user.save()

    # 4 realistic outpatient doctors
    doctors_seed = [
        (
            "Dr. Ayesha Kamran",
            "General Physician",
            "MBBS, FCPS (Medicine)",
            "1500.00",
            "800.00",
            "Room 101",
            ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
            time(9, 0),
            time(17, 0),
            15,
            "+923001110101",
        ),
        (
            "Dr. Sana Tariq",
            "Gynecologist",
            "MBBS, FCPS (Obs & Gynae)",
            "2500.00",
            "1200.00",
            "Room 102",
            ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
            time(10, 0),
            time(18, 0),
            20,
            "+923001110102",
        ),
        (
            "Dr. Bilal Mahmood",
            "Pediatrician",
            "MBBS, DCH, FCPS (Paeds)",
            "2000.00",
            "1000.00",
            "Room 103",
            ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
            time(9, 30),
            time(16, 30),
            15,
            "+923001110103",
        ),
        (
            "Dr. Hina Siddiqui",
            "Dermatologist",
            "MBBS, FCPS (Dermatology)",
            "2200.00",
            "1100.00",
            "Room 104",
            ["Mon", "Tue", "Wed", "Thu", "Fri"],
            time(11, 0),
            time(19, 0),
            20,
            "+923001110104",
        ),
    ]
    doc_by_name = {}
    for name, spec, qual, cfee, ffee, room, days, st, et, slot, phone in doctors_seed:
        doc, _ = ClinicDoctor.objects.update_or_create(
            company=company,
            full_name=name,
            defaults={
                "specialization": spec,
                "qualification": qual,
                "consultation_fee": Decimal(cfee),
                "follow_up_fee": Decimal(ffee),
                "room_number": room,
                "available_days": days,
                "start_time": st,
                "end_time": et,
                "slot_duration_minutes": slot,
                "phone": phone,
                "is_active": True,
            },
        )
        doc_by_name[name] = doc

    # 8 Clinic Services & Procedures
    services_seed = [
        ("General Consultation", ClinicService.CAT_CONSULTATION, "1500.00", 15),
        ("Follow-Up Visit", ClinicService.CAT_FOLLOW_UP, "800.00", 10),
        ("ECG (12-Lead)", ClinicService.CAT_DIAGNOSTIC, "1200.00", 15),
        ("Nebulization", ClinicService.CAT_PROCEDURE, "500.00", 15),
        ("Blood Sugar Check (Random)", ClinicService.CAT_DIAGNOSTIC, "300.00", 10),
        ("Wound Dressing", ClinicService.CAT_PROCEDURE, "900.00", 20),
        ("IV Drip Administration", ClinicService.CAT_PROCEDURE, "1000.00", 30),
        ("Skin Allergy / Patch Test", ClinicService.CAT_DIAGNOSTIC, "2500.00", 25),
    ]
    srv_by_name = {}
    for sname, scat, sprice, sdur in services_seed:
        srv, _ = ClinicService.objects.update_or_create(
            company=company,
            name=sname,
            defaults={
                "category": scat,
                "price": Decimal(sprice),
                "duration_minutes": sdur,
                "is_active": True,
            },
        )
        srv_by_name[sname] = srv

    # 6 Clinic Patients
    patients_seed = [
        ("CLN-1001", "Fatima Zahra", "+923002223344", "Female", 29, "O+", "Sulfa drugs", "Seasonal allergies"),
        ("CLN-1002", "Hamza Ali", "+923214445577", "Male", 38, "B+", "", "Mild hypertension"),
        ("CLN-1003", "Zara Sheikh", "+923337778800", "Female", 32, "A+", "", "Prenatal follow-up"),
        ("CLN-1004", "Ayan Raza", "+923459990022", "Male", 7, "O+", "Peanuts", "Mild childhood asthma"),
        ("CLN-1005", "Mariam Nawaz", "+923018889911", "Female", 25, "AB+", "", "Eczema"),
        ("CLN-1006", "Kamran Akmal", "+923126667788", "Male", 46, "B-", "Aspirin", "Type 2 Diabetes"),
    ]
    pat_by_code = {}
    for code, fname, phone, gender, age, bg, allergies, hist in patients_seed:
        pat, _ = ClinicPatient.objects.update_or_create(
            company=company,
            patient_code=code,
            defaults={
                "full_name": fname,
                "phone": phone,
                "gender": gender,
                "age": age,
                "blood_group": bg,
                "allergies": allergies,
                "medical_history": hist,
            },
        )
        pat_by_code[code] = pat

    # 6 Appointments (today's live queue + tomorrow upcoming)
    appts_seed = [
        (
            "Dr. Ayesha Kamran",
            today,
            1,
            time(9, 30),
            "CLN-1002",
            "General Consultation",
            ClinicAppointment.VISIT_NEW,
            ClinicAppointment.SRC_RECEPTION,
            ClinicAppointment.STATUS_COMPLETED,
            "1500.00",
            ClinicAppointment.PAYMENT_PAID,
            "BP checked & prescription issued",
        ),
        (
            "Dr. Ayesha Kamran",
            today,
            2,
            time(10, 15),
            "CLN-1006",
            "Blood Sugar Check (Random)",
            ClinicAppointment.VISIT_FOLLOW_UP,
            ClinicAppointment.SRC_WHATSAPP,
            ClinicAppointment.STATUS_IN_CONSULTATION,
            "800.00",
            ClinicAppointment.PAYMENT_PAID,
            "Routine diabetes follow-up",
        ),
        (
            "Dr. Ayesha Kamran",
            today,
            3,
            time(10, 45),
            "CLN-1001",
            "General Consultation",
            ClinicAppointment.VISIT_NEW,
            ClinicAppointment.SRC_WEB_AGENT,
            ClinicAppointment.STATUS_CHECKED_IN,
            "1500.00",
            ClinicAppointment.PAYMENT_UNPAID,
            "Seasonal flu & cough",
        ),
        (
            "Dr. Sana Tariq",
            today,
            1,
            time(11, 0),
            "CLN-1003",
            None,
            ClinicAppointment.VISIT_FOLLOW_UP,
            ClinicAppointment.SRC_WHATSAPP,
            ClinicAppointment.STATUS_IN_CONSULTATION,
            "1200.00",
            ClinicAppointment.PAYMENT_PAID,
            "Monthly prenatal checkup",
        ),
        (
            "Dr. Bilal Mahmood",
            today,
            1,
            time(11, 30),
            "CLN-1004",
            "Nebulization",
            ClinicAppointment.VISIT_PROCEDURE,
            ClinicAppointment.SRC_RECEPTION,
            ClinicAppointment.STATUS_CHECKED_IN,
            "500.00",
            ClinicAppointment.PAYMENT_PAID,
            "Wheezing — needs nebulizer session",
        ),
        (
            "Dr. Hina Siddiqui",
            today + timedelta(days=1),
            1,
            time(12, 0),
            "CLN-1005",
            "Skin Allergy / Patch Test",
            ClinicAppointment.VISIT_NEW,
            ClinicAppointment.SRC_WHATSAPP,
            ClinicAppointment.STATUS_SCHEDULED,
            "2500.00",
            ClinicAppointment.PAYMENT_UNPAID,
            "Booked via WhatsApp AI for tomorrow",
        ),
    ]

    created_appts = []
    for doc_name, dt, tok, tm, pcode, srv_name, vtype, src, st, fee, pay_st, notes in appts_seed:
        doc = doc_by_name[doc_name]
        pat = pat_by_code[pcode]
        srv = srv_by_name[srv_name] if srv_name else None
        appt_obj, _ = ClinicAppointment.objects.update_or_create(
            company=company,
            doctor=doc,
            appointment_date=dt,
            token_number=tok,
            defaults={
                "patient": pat,
                "service": srv,
                "patient_name": pat.full_name,
                "patient_phone": pat.phone,
                "appointment_time": tm,
                "visit_type": vtype,
                "source": src,
                "status": st,
                "fee": Decimal(fee),
                "payment_status": pay_st,
                "notes": notes,
            },
        )
        created_appts.append(appt_obj)

    # --- Phase 2: 3 Sample Prescriptions (mix of C and F vitals) ---
    rx_seed = [
        (
            "CRX-1001",
            pat_by_code["CLN-1002"],
            doc_by_name["Dr. Ayesha Kamran"],
            created_appts[0],
            "Mild occipital headache and elevated BP",
            "Essential Hypertension (Stage 1)",
            {"bp": "140/90", "pulse": "78", "temp": "98.6", "temp_unit": "F", "weight": "76", "spo2": "98"},
            [
                {"name": "Norvasc 5mg", "dosage": "5mg", "frequency": "1 tab OD", "duration": "30 days", "instructions": "Morning after breakfast"},
                {"name": "Panadol 500mg", "dosage": "500mg", "frequency": "SOS", "duration": "5 days", "instructions": "For headache only"},
            ],
            "Low salt diet, daily 30-min walk, home BP log.",
            today + timedelta(days=14),
        ),
        (
            "CRX-1002",
            pat_by_code["CLN-1006"],
            doc_by_name["Dr. Ayesha Kamran"],
            created_appts[1],
            "Routine diabetes review and fatigue",
            "Type 2 Diabetes Mellitus — Controlled",
            {"bp": "125/80", "pulse": "82", "temp": "37.1", "temp_unit": "C", "weight": "72", "spo2": "99"},
            [
                {"name": "Glucophage 500mg", "dosage": "500mg", "frequency": "1 tab BD", "duration": "30 days", "instructions": "After lunch & dinner"},
                {"name": "Surbex-Z", "dosage": "1 tab", "frequency": "OD", "duration": "30 days", "instructions": "After breakfast"},
            ],
            "Repeat HbA1c before next visit; avoid sugary beverages.",
            today + timedelta(days=30),
        ),
        (
            "CRX-1003",
            pat_by_code["CLN-1004"],
            doc_by_name["Dr. Bilal Mahmood"],
            created_appts[4],
            "Mild wheezing and dry cough since last night",
            "Acute Bronchospasm / Mild Asthma Exacerbation",
            {"bp": "100/65", "pulse": "102", "temp": "38.2", "temp_unit": "C", "weight": "24", "spo2": "97"},
            [
                {"name": "Ventolin Nebulizer Solution", "dosage": "2.5mg", "frequency": "BD", "duration": "5 days", "instructions": "Via nebulizer with 2ml NS"},
                {"name": "Calpol Syrup 120mg/5ml", "dosage": "7.5ml", "frequency": "TDS", "duration": "3 days", "instructions": "If fever > 38 C"},
            ],
            "Warm fluids, steam inhalation, avoid cold drinks & dust.",
            today + timedelta(days=5),
        ),
    ]
    for rx_num, pat, doc, appt, cc, diag, vit, meds, adv, fdt in rx_seed:
        ClinicPrescription.objects.update_or_create(
            company=company,
            rx_number=rx_num,
            defaults={
                "patient": pat,
                "doctor": doc,
                "appointment": appt,
                "chief_complaint": cc,
                "diagnosis": diag,
                "vitals": vit,
                "medications": meds,
                "advice": adv,
                "follow_up_date": fdt,
            },
        )

    # --- Phase 2: 4 Sample Invoices (consultation + procedure items, paid/partial/unpaid) ---
    inv_seed = [
        (
            "CINV-1001",
            pat_by_code["CLN-1002"],
            created_appts[0],
            Decimal("0.00"),
            Decimal("1500.00"),
            ClinicInvoice.PAYMENT_PAID,
            ClinicInvoice.METHOD_CASH,
            "OPD Consultation paid at reception",
            [(srv_by_name["General Consultation"], "General Consultation — Dr. Ayesha Kamran", 1, Decimal("1500.00"))],
        ),
        (
            "CINV-1002",
            pat_by_code["CLN-1006"],
            created_appts[1],
            Decimal("100.00"),
            Decimal("1000.00"),
            ClinicInvoice.PAYMENT_PAID,
            ClinicInvoice.METHOD_CARD,
            "Follow-up + random blood sugar check",
            [
                (srv_by_name["Follow-Up Visit"], "Follow-Up Visit — Dr. Ayesha Kamran", 1, Decimal("800.00")),
                (srv_by_name["Blood Sugar Check (Random)"], "Blood Sugar Check (Random)", 1, Decimal("300.00")),
            ],
        ),
        (
            "CINV-1003",
            pat_by_code["CLN-1004"],
            created_appts[4],
            Decimal("0.00"),
            Decimal("500.00"),
            ClinicInvoice.PAYMENT_PARTIAL,
            ClinicInvoice.METHOD_CASH,
            "Advance paid for pediatric consult + nebulization",
            [
                (None, "Pediatric Consultation — Dr. Bilal Mahmood", 1, Decimal("2000.00")),
                (srv_by_name["Nebulization"], "Nebulization Session", 1, Decimal("500.00")),
            ],
        ),
        (
            "CINV-1004",
            pat_by_code["CLN-1001"],
            created_appts[2],
            Decimal("0.00"),
            Decimal("0.00"),
            ClinicInvoice.PAYMENT_UNPAID,
            ClinicInvoice.METHOD_CASH,
            "Pending settlement at counter",
            [
                (srv_by_name["General Consultation"], "General Consultation — Dr. Ayesha Kamran", 1, Decimal("1500.00")),
                (srv_by_name["ECG (12-Lead)"], "ECG (12-Lead)", 1, Decimal("1200.00")),
            ],
        ),
    ]
    for inv_num, pat, appt, disc, paid_amt, pstat, pmethod, notes, items_list in inv_seed:
        subtotal = sum((p * Decimal(q)) for _, _, q, p in items_list)
        total = max(Decimal("0.00"), subtotal - disc)
        inv, _ = ClinicInvoice.objects.update_or_create(
            company=company,
            invoice_number=inv_num,
            defaults={
                "patient": pat,
                "appointment": appt,
                "subtotal": subtotal,
                "discount": disc,
                "total_amount": total,
                "amount_paid": paid_amt,
                "payment_status": pstat,
                "payment_method": pmethod,
                "notes": notes,
            },
        )
        if not inv.items.exists():
            for srv, desc, qty, price in items_list:
                ClinicInvoiceItem.objects.create(
                    invoice=inv,
                    service=srv,
                    description=desc,
                    quantity=qty,
                    unit_price=price,
                    line_total=(price * Decimal(qty)).quantize(Decimal("0.01")),
                )

    print("=" * 60)
    print(f"Seeded {DEMO_COMPANY_NAME} (company_id={company.id}, business_type='{company.business_type}')")
    print(
        f"Doctors: {len(doctors_seed)} | Services: {len(services_seed)} | "
        f"Patients: {len(patients_seed)} | Appointments: {len(appts_seed)} | "
        f"Prescriptions: {len(rx_seed)} | Invoices: {len(inv_seed)}"
    )
    print("-" * 60)
    print("DEMO CLINIC OWNER LOGIN CREDENTIALS:")
    print(f"  Email:    {DEMO_EMAIL}")
    print(f"  Password: {DEMO_PASSWORD}")
    print("=" * 60)


if __name__ == "__main__":
    seed()
