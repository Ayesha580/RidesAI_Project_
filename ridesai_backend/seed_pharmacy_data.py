"""
Idempotent Demo Seeder for Pharmacy Vertical: CarePlus Pharmacy.
Run: python ridesai_backend/seed_pharmacy_data.py
"""

import os
import sys
from datetime import timedelta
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
    PharmacyBatch,
    PharmacyCustomer,
    PharmacyMedicine,
    PharmacyOrder,
    PharmacyOrderItem,
    PharmacyPrescriptionUpload,
    PharmacyRefillReminder,
)


DEMO_EMAIL = "owner@carepluspharmacy.pk"
DEMO_USERNAME = "careplus_owner"
DEMO_PASSWORD = "Pharmacy123!"
DEMO_COMPANY_NAME = "CarePlus Pharmacy"


def seed():
    today = timezone.localdate()

    company, created = Company.objects.get_or_create(
        name=DEMO_COMPANY_NAME,
        defaults={
            "business_type": "pharmacy",
            "status": Company.STATUS_ACTIVE,
            "payment_status": Company.PAYMENT_OK,
            "subscription_status": Company.SUBSCRIPTION_ACTIVE,
            "is_manual_override": True,
            "is_approved": True,
            "agent_enabled": True,
            "phone": "+92-300-5551200",
            "address": "Main Boulevard, Gulberg III, Lahore",
        },
    )
    if not created:
        company.business_type = "pharmacy"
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
            first_name="Dr. Salman",
            last_name="Qureshi",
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

    # 15 realistic Pakistani / international medicines (mix of OTC & Rx, 2 low-stock, 2 expiring-soon)
    medicines_seed = [
        # OTC
        ("Panadol 500mg", "Paracetamol", "CP-PAN-500", "tablet", "GSK Pakistan", "500mg", False, 30, "35.00", [
            ("PAN-26A", today + timedelta(days=320), 180, "25.00", "35.00", "Muller & Phipps"),
        ]),
        ("Brufen 400mg", "Ibuprofen", "CP-BRU-400", "tablet", "Abbott Pakistan", "400mg", False, 25, "65.00", [
            ("BRU-26B", today + timedelta(days=240), 120, "48.00", "65.00", "Abbott Distributors"),
        ]),
        ("Disprin 300mg", "Aspirin", "CP-DIS-300", "tablet", "Reckitt Benckiser", "300mg", False, 20, "40.00", [
            ("DIS-26A", today + timedelta(days=290), 95, "28.00", "40.00", "Premier Pharma"),
        ]),
        ("Pedialyte / ORS Sachet", "Oral Rehydration Salts", "CP-ORS-001", "otc", "Searle Pakistan", "20.5g", False, 40, "30.00", [
            ("ORS-26C", today + timedelta(days=18), 60, "20.00", "30.00", "Searle Direct"),  # Expiring soon #1
        ]),
        ("Calpol Syrup 120mg/5ml", "Paracetamol Suspension", "CP-CAL-120", "syrup", "GSK Pakistan", "60ml", False, 15, "135.00", [
            ("CAL-26A", today + timedelta(days=190), 42, "105.00", "135.00", "Muller & Phipps"),
        ]),
        ("Surbex-Z", "Vitamin B-Complex + Zinc", "CP-SBX-001", "tablet", "Abbott Pakistan", "30 Tabs", False, 15, "420.00", [
            ("SBX-26A", today + timedelta(days=270), 55, "340.00", "420.00", "Abbott Distributors"),
        ]),
        ("Polyfax Skin Ointment", "Polymyxin B + Bacitracin", "CP-PLF-020", "ointment", "GSK Pakistan", "20g", False, 12, "145.00", [
            ("PLF-26A", today + timedelta(days=210), 34, "110.00", "145.00", "Muller & Phipps"),
        ]),
        ("Tears Naturale II Drops", "Dextran + Hypromellose", "CP-TNR-015", "drops", "Alcon", "15ml", False, 10, "580.00", [
            ("TNR-26A", today + timedelta(days=150), 22, "470.00", "580.00", "Alcon Supply"),
        ]),
        ("Accu-Chek Active Strips", "Blood Glucose Test Strips", "CP-ACK-050", "device", "Roche Diagnostics", "50 Strips", False, 10, "2450.00", [
            ("ACK-26A", today + timedelta(days=25), 14, "2100.00", "2450.00", "Roche Pakistan"),  # Expiring soon #2
        ]),
        # Prescription Required (Rx)
        ("Augmentin 625mg", "Amoxicillin + Clavulanic Acid", "CP-AUG-625", "tablet", "GSK Pakistan", "625mg", True, 20, "345.00", [
            ("AUG-26A", today + timedelta(days=260), 75, "285.00", "345.00", "Muller & Phipps"),
        ]),
        ("Glucophage 500mg", "Metformin HCl", "CP-GLU-500", "tablet", "Martin Dow", "500mg", True, 25, "195.00", [
            ("GLU-26A", today + timedelta(days=340), 110, "155.00", "195.00", "Martin Dow Dist."),
        ]),
        ("Norvasc 5mg", "Amlodipine Besylate", "CP-NOR-005", "tablet", "Pfizer Pakistan", "5mg", True, 20, "290.00", [
            ("NOR-26A", today + timedelta(days=280), 8, "230.00", "290.00", "Pfizer Direct"),  # Low stock #1
        ]),
        ("Lipitor 20mg", "Atorvastatin Calcium", "CP-LIP-020", "tablet", "Pfizer Pakistan", "20mg", True, 15, "680.00", [
            ("LIP-26A", today + timedelta(days=310), 6, "560.00", "680.00", "Pfizer Direct"),  # Low stock #2
        ]),
        ("Risek 40mg", "Omeprazole", "CP-RSK-040", "capsule", "Getz Pharma", "40mg", True, 20, "390.00", [
            ("RSK-26A", today + timedelta(days=230), 64, "315.00", "390.00", "Getz Distributors"),
        ]),
        ("Clexane 40mg Injection", "Enoxaparin Sodium", "CP-CLX-040", "injection", "Sanofi Aventis", "40mg/0.4ml", True, 10, "1450.00", [
            ("CLX-26A", today + timedelta(days=180), 18, "1220.00", "1450.00", "Sanofi Cold Chain"),
        ]),
    ]

    med_by_sku = {}
    med_count = 0
    batch_count = 0
    for brand, generic, sku, cat, mfg, strength, rx_req, reorder, price, batches in medicines_seed:
        med, _ = PharmacyMedicine.objects.update_or_create(
            company=company,
            sku=sku,
            defaults={
                "brand_name": brand,
                "generic_name": generic,
                "category": cat,
                "manufacturer": mfg,
                "dosage_strength": strength,
                "requires_prescription": rx_req,
                "reorder_level": reorder,
                "unit_price": Decimal(price),
                "is_active": True,
            },
        )
        med_by_sku[sku] = med
        med_count += 1
        for b_num, exp, qty, cost, retail, supplier in batches:
            PharmacyBatch.objects.update_or_create(
                company=company,
                medicine=med,
                batch_number=b_num,
                defaults={
                    "expiry_date": exp,
                    "quantity_available": qty,
                    "cost_price": Decimal(cost),
                    "retail_price": Decimal(retail),
                    "supplier_name": supplier,
                },
            )
            batch_count += 1

    # --- Phase 2: Customers, Orders, Rx Uploads & Refill Reminders (Idempotent) ---
    customers_seed = [
        ("Ayesha Siddiqui", "+923001112233", "ayesha.s@example.pk", "House 14-B, Block K, Gulberg II, Lahore", "Penicillin sensitivity", "Hypertension"),
        ("Bilal Ahmed", "+923214445566", "bilal.a@example.pk", "Flat 302, Askari XI, Lahore", "", "Type 2 Diabetes"),
        ("Sana Tariq", "+923337778899", "sana.t@example.pk", "28-C, DHA Phase 5, Lahore", "Aspirin", ""),
        ("Usman Farooq", "+923459990011", "usman.f@example.pk", "Street 9, Model Town, Lahore", "", "Hyperlipidemia"),
    ]
    cust_by_phone = {}
    for full_name, phone, email, addr, allergies, chronic in customers_seed:
        cust, _ = PharmacyCustomer.objects.update_or_create(
            company=company,
            phone=phone,
            defaults={
                "full_name": full_name,
                "email": email,
                "address": addr,
                "allergies": allergies,
                "chronic_conditions": chronic,
            },
        )
        cust_by_phone[phone] = cust

    orders_seed = [
        {
            "order_number": "RXO-1001",
            "phone": "+923337778899",
            "order_type": PharmacyOrder.TYPE_WALK_IN,
            "source": PharmacyOrder.SRC_POS,
            "status": PharmacyOrder.STATUS_COMPLETED,
            "requires_rx": False,
            "stock_deducted": True,
            "payment_status": PharmacyOrder.PAYMENT_PAID,
            "payment_method": PharmacyOrder.METHOD_CASH,
            "delivery_fee": Decimal("0.00"),
            "notes": "Walk-in OTC purchase",
            "items": [("CP-PAN-500", 2), ("CP-BRU-400", 1)],
        },
        {
            "order_number": "RXO-1002",
            "phone": "+923001112233",
            "order_type": PharmacyOrder.TYPE_DELIVERY,
            "source": PharmacyOrder.SRC_WHATSAPP,
            "status": PharmacyOrder.STATUS_AWAITING_RX,
            "requires_rx": True,
            "stock_deducted": False,
            "payment_status": PharmacyOrder.PAYMENT_UNPAID,
            "payment_method": PharmacyOrder.METHOD_COD,
            "delivery_fee": Decimal("150.00"),
            "notes": "Ordered via WhatsApp — awaiting pharmacist Rx verification",
            "items": [("CP-AUG-625", 1), ("CP-PAN-500", 1)],
        },
        {
            "order_number": "RXO-1003",
            "phone": "+923459990011",
            "order_type": PharmacyOrder.TYPE_DELIVERY,
            "source": PharmacyOrder.SRC_DASHBOARD,
            "status": PharmacyOrder.STATUS_PACKED,
            "requires_rx": False,
            "stock_deducted": True,
            "payment_status": PharmacyOrder.PAYMENT_PAID,
            "payment_method": PharmacyOrder.METHOD_CARD,
            "delivery_fee": Decimal("150.00"),
            "notes": "Packed & ready for courier pickup",
            "items": [("CP-SBX-001", 1), ("CP-CAL-120", 1)],
        },
        {
            "order_number": "RXO-1004",
            "phone": "+923214445566",
            "order_type": PharmacyOrder.TYPE_DELIVERY,
            "source": PharmacyOrder.SRC_WHATSAPP,
            "status": PharmacyOrder.STATUS_OUT_FOR_DELIVERY,
            "requires_rx": True,
            "stock_deducted": True,
            "payment_status": PharmacyOrder.PAYMENT_UNPAID,
            "payment_method": PharmacyOrder.METHOD_COD,
            "delivery_fee": Decimal("150.00"),
            "notes": "Monthly chronic refill — Rx verified",
            "items": [("CP-GLU-500", 2), ("CP-NOR-005", 1)],
        },
    ]

    orders_by_num = {}
    for row in orders_seed:
        cust = cust_by_phone[row["phone"]]
        subtotal = Decimal("0.00")
        for sku, qty in row["items"]:
            subtotal += med_by_sku[sku].unit_price * Decimal(qty)
        total = subtotal + row["delivery_fee"]

        order, _ = PharmacyOrder.objects.update_or_create(
            company=company,
            order_number=row["order_number"],
            defaults={
                "customer": cust,
                "customer_name": cust.full_name,
                "customer_phone": cust.phone,
                "delivery_address": cust.address if row["order_type"] == PharmacyOrder.TYPE_DELIVERY else "",
                "order_type": row["order_type"],
                "source": row["source"],
                "status": row["status"],
                "requires_rx": row["requires_rx"],
                "stock_deducted": row["stock_deducted"],
                "subtotal": subtotal,
                "discount": Decimal("0.00"),
                "delivery_fee": row["delivery_fee"],
                "total_amount": total,
                "payment_status": row["payment_status"],
                "payment_method": row["payment_method"],
                "notes": row["notes"],
            },
        )
        orders_by_num[row["order_number"]] = order
        if not order.items.exists():
            for sku, qty in row["items"]:
                med = med_by_sku[sku]
                first_batch = med.batches.order_by("expiry_date").first()
                PharmacyOrderItem.objects.create(
                    order=order,
                    medicine=med,
                    batch=first_batch if row["stock_deducted"] else None,
                    batch_allocations=(
                        [{"batch_id": first_batch.id, "batch_number": first_batch.batch_number, "qty": qty}]
                        if (row["stock_deducted"] and first_batch)
                        else []
                    ),
                    medicine_name=med.brand_name,
                    quantity=qty,
                    unit_price=med.unit_price,
                    line_total=med.unit_price * Decimal(qty),
                    requires_prescription=med.requires_prescription,
                )

    # 2 Rx Uploads (1 pending, 1 approved)
    rx_seed = [
        (
            orders_by_num["RXO-1002"],
            cust_by_phone["+923001112233"],
            "Dr. Tariq Mahmood",
            "https://placehold.co/600x400/fff5ff/1f2937?text=Rx+Prescription+%E2%80%94+Augmentin+625mg",
            PharmacyPrescriptionUpload.STATUS_PENDING,
            None,
            "",
        ),
        (
            orders_by_num["RXO-1004"],
            cust_by_phone["+923214445566"],
            "Dr. Kamran Siddiqui",
            "https://placehold.co/600x400/f0fdf4/166534?text=Verified+Rx+%E2%80%94+Glucophage+%2B+Norvasc",
            PharmacyPrescriptionUpload.STATUS_APPROVED,
            user,
            "Verified valid physician stamp and dosage for 30-day supply.",
        ),
    ]
    for ord_obj, cust, doc_name, img_url, st, reviewer, notes in rx_seed:
        PharmacyPrescriptionUpload.objects.update_or_create(
            company=company,
            order=ord_obj,
            defaults={
                "customer": cust,
                "customer_name": cust.full_name,
                "customer_phone": cust.phone,
                "doctor_name": doc_name,
                "image_url": img_url,
                "status": st,
                "reviewed_by": reviewer,
                "review_notes": notes,
                "reviewed_at": timezone.now() if reviewer else None,
            },
        )

    # 2 Upcoming Refill Reminders
    refills_seed = [
        (cust_by_phone["+923214445566"], med_by_sku["CP-GLU-500"], 30, today + timedelta(days=5)),
        (cust_by_phone["+923001112233"], med_by_sku["CP-NOR-005"], 30, today + timedelta(days=2)),
    ]
    for cust, med, days, next_dt in refills_seed:
        PharmacyRefillReminder.objects.update_or_create(
            company=company,
            customer=cust,
            medicine=med,
            defaults={
                "dosage_days": days,
                "next_refill_date": next_dt,
                "status": PharmacyRefillReminder.STATUS_UPCOMING,
            },
        )

    print("=" * 60)
    print(f"Seeded {DEMO_COMPANY_NAME} (company_id={company.id}, business_type='{company.business_type}')")
    print(f"Medicines: {med_count} | Batches: {batch_count}")
    print(f"Customers: {len(customers_seed)} | Orders: {len(orders_seed)} | Rx Uploads: {len(rx_seed)} | Refills: {len(refills_seed)}")
    print("-" * 60)
    print("DEMO PHARMACY OWNER LOGIN CREDENTIALS:")
    print(f"  Email:    {DEMO_EMAIL}")
    print(f"  Password: {DEMO_PASSWORD}")
    print("=" * 60)


if __name__ == "__main__":
    seed()
