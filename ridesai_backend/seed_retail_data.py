"""
Idempotent Demo Seeder for Retail Vertical: UrbanThread & Tech Retail.
Run: python ridesai_backend/seed_retail_data.py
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
    RetailCustomer,
    RetailOrder,
    RetailOrderItem,
    RetailProduct,
    RetailReturn,
    RetailVariant,
)
from operations.retail_views import _sync_product_variant_stock

DEMO_EMAIL = "owner@urbanthreadretail.pk"
DEMO_USERNAME = "urbanthread_owner"
DEMO_PASSWORD = "Retail123!"
DEMO_COMPANY_NAME = "UrbanThread & Tech Retail"


def seed():
    now = timezone.now()

    company, created = Company.objects.get_or_create(
        name=DEMO_COMPANY_NAME,
        defaults={
            "business_type": "retail",
            "status": Company.STATUS_ACTIVE,
            "payment_status": Company.PAYMENT_OK,
            "subscription_status": Company.SUBSCRIPTION_ACTIVE,
            "is_manual_override": True,
            "is_approved": True,
            "agent_enabled": True,
            "phone": "+92-300-4449900",
            "address": "Shop 14, Gulberg Galleria, Main Boulevard, Lahore",
        },
    )
    if not created:
        company.business_type = "retail"
        company.status = Company.STATUS_ACTIVE
        company.payment_status = Company.PAYMENT_OK
        company.subscription_status = Company.SUBSCRIPTION_ACTIVE
        company.is_manual_override = True
        company.is_approved = True
        company.agent_enabled = True
        company.save()

    owner, user_created = User.objects.get_or_create(
        email=DEMO_EMAIL,
        defaults={
            "username": DEMO_USERNAME,
            "first_name": "Hamza",
            "last_name": "Malik",
            "role": User.ROLE_OWNER,
            "company": company,
            "is_active": True,
        },
    )
    if user_created:
        owner.set_password(DEMO_PASSWORD)
        owner.save()
    else:
        owner.company = company
        owner.role = User.ROLE_OWNER
        owner.is_active = True
        owner.set_password(DEMO_PASSWORD)
        owner.save()

    # 8 Realistic Products (variants + simple items + low stock alerts)
    catalog_spec = [
        {
            "sku": "RTL-1001",
            "name": "Classic Cotton Oxford Shirt",
            "brand": "UrbanThread",
            "category": RetailProduct.CAT_APPAREL,
            "description": "100% combed cotton tailored casual button-down shirt.",
            "cost_price": Decimal("1850.00"),
            "selling_price": Decimal("3490.00"),
            "tax_percent": Decimal("0.00"),
            "low_stock_threshold": 5,
            "barcode": "896400100101",
            "variants": [
                {"variant_sku": "RTL-1001-M-WHT", "size": "M", "color": "White", "spec_label": "", "price_override": None, "stock_qty": 14},
                {"variant_sku": "RTL-1001-L-NVY", "size": "L", "color": "Navy", "spec_label": "", "price_override": None, "stock_qty": 10},
                {"variant_sku": "RTL-1001-XL-BLK", "size": "XL", "color": "Black", "spec_label": "", "price_override": None, "stock_qty": 4},
            ],
        },
        {
            "sku": "RTL-1002",
            "name": "Slim Fit Stretch Chinos",
            "brand": "UrbanThread",
            "category": RetailProduct.CAT_APPAREL,
            "description": "Breathable twill stretch trousers for office and casual wear.",
            "cost_price": Decimal("2100.00"),
            "selling_price": Decimal("3990.00"),
            "tax_percent": Decimal("0.00"),
            "low_stock_threshold": 6,
            "barcode": "896400100202",
            "variants": [
                {"variant_sku": "RTL-1002-32-KHK", "size": "32", "color": "Khaki", "spec_label": "", "price_override": None, "stock_qty": 3},
                {"variant_sku": "RTL-1002-34-CHR", "size": "34", "color": "Charcoal", "spec_label": "", "price_override": None, "stock_qty": 2},
            ],
        },
        {
            "sku": "RTL-1003",
            "name": "Pro ANC Wireless Earbuds",
            "brand": "SoundPulse",
            "category": RetailProduct.CAT_ELECTRONICS,
            "description": "Active noise cancellation earbuds with USB-C fast charging case.",
            "cost_price": Decimal("6200.00"),
            "selling_price": Decimal("9490.00"),
            "tax_percent": Decimal("5.00"),
            "low_stock_threshold": 5,
            "barcode": "896400100303",
            "variants": [
                {"variant_sku": "RTL-1003-WHT-ANC", "size": "", "color": "White", "spec_label": "USB-C ANC", "price_override": None, "stock_qty": 2},
                {"variant_sku": "RTL-1003-BLK-ANC", "size": "", "color": "Midnight", "spec_label": "USB-C ANC", "price_override": Decimal("9790.00"), "stock_qty": 2},
            ],
        },
        {
            "sku": "RTL-1004",
            "name": "Smart Fitness Watch Series 5",
            "brand": "PulseTech",
            "category": RetailProduct.CAT_ELECTRONICS,
            "description": "AMOLED health & sports smartwatch with 7-day battery life.",
            "cost_price": Decimal("8500.00"),
            "selling_price": Decimal("13500.00"),
            "tax_percent": Decimal("5.00"),
            "low_stock_threshold": 4,
            "barcode": "896400100404",
            "variants": [
                {"variant_sku": "RTL-1004-44-BLK", "size": "44mm", "color": "Black", "spec_label": "AMOLED", "price_override": None, "stock_qty": 8},
                {"variant_sku": "RTL-1004-40-SLV", "size": "40mm", "color": "Silver", "spec_label": "AMOLED", "price_override": Decimal("12900.00"), "stock_qty": 6},
            ],
        },
        {
            "sku": "RTL-1005",
            "name": "Urban Runner Knit Sneakers",
            "brand": "StrideLab",
            "category": RetailProduct.CAT_FOOTWEAR,
            "description": "Lightweight cushioned knit sneakers built for all-day walking.",
            "cost_price": Decimal("3800.00"),
            "selling_price": Decimal("6990.00"),
            "tax_percent": Decimal("0.00"),
            "low_stock_threshold": 5,
            "barcode": "896400100505",
            "variants": [
                {"variant_sku": "RTL-1005-41-BLK", "size": "41", "color": "Black", "spec_label": "", "price_override": None, "stock_qty": 7},
                {"variant_sku": "RTL-1005-42-WHT", "size": "42", "color": "White", "spec_label": "", "price_override": None, "stock_qty": 9},
                {"variant_sku": "RTL-1005-43-GRY", "size": "43", "color": "Grey", "spec_label": "", "price_override": None, "stock_qty": 5},
            ],
        },
        {
            "sku": "RTL-1006",
            "name": "Full-Grain Leather Bifold Wallet",
            "brand": "CraftHide",
            "category": RetailProduct.CAT_ACCESSORIES,
            "description": "RFID-blocking handcrafted leather wallet with 8 card slots.",
            "cost_price": Decimal("1200.00"),
            "selling_price": Decimal("2490.00"),
            "tax_percent": Decimal("0.00"),
            "stock_qty": 3,
            "low_stock_threshold": 5,
            "barcode": "896400100606",
            "variants": [],
        },
        {
            "sku": "RTL-1007",
            "name": "Minimalist Ceramic Pour-Over Set",
            "brand": "HearthCraft",
            "category": RetailProduct.CAT_HOME_LIVING,
            "description": "Matte stoneware coffee dripper & carafe for 4 cups.",
            "cost_price": Decimal("2200.00"),
            "selling_price": Decimal("4250.00"),
            "tax_percent": Decimal("0.00"),
            "stock_qty": 11,
            "low_stock_threshold": 4,
            "barcode": "896400100707",
            "variants": [],
        },
        {
            "sku": "RTL-1008",
            "name": "65W GaN Fast Travel Charger",
            "brand": "VoltEdge",
            "category": RetailProduct.CAT_ELECTRONICS,
            "description": "Dual USB-C PD + USB-A compact GaN laptop & phone adapter.",
            "cost_price": Decimal("2600.00"),
            "selling_price": Decimal("4490.00"),
            "tax_percent": Decimal("5.00"),
            "stock_qty": 2,
            "low_stock_threshold": 5,
            "barcode": "896400100808",
            "variants": [],
        },
    ]

    prod_map = {}
    var_map = {}
    for pspec in catalog_spec:
        has_vars = len(pspec["variants"]) > 0
        prod, _ = RetailProduct.objects.update_or_create(
            company=company,
            sku=pspec["sku"],
            defaults={
                "name": pspec["name"],
                "brand": pspec["brand"],
                "category": pspec["category"],
                "description": pspec["description"],
                "cost_price": pspec["cost_price"],
                "selling_price": pspec["selling_price"],
                "tax_percent": pspec["tax_percent"],
                "stock_qty": 0 if has_vars else pspec.get("stock_qty", 0),
                "low_stock_threshold": pspec["low_stock_threshold"],
                "barcode": pspec["barcode"],
                "has_variants": has_vars,
                "is_active": True,
            },
        )
        prod_map[pspec["sku"]] = prod
        for vspec in pspec["variants"]:
            vobj, _ = RetailVariant.objects.update_or_create(
                company=company,
                variant_sku=vspec["variant_sku"],
                defaults={
                    "product": prod,
                    "size": vspec["size"],
                    "color": vspec["color"],
                    "spec_label": vspec["spec_label"],
                    "price_override": vspec["price_override"],
                    "stock_qty": vspec["stock_qty"],
                    "is_active": True,
                },
            )
            var_map[vspec["variant_sku"]] = vobj
        if has_vars:
            _sync_product_variant_stock(prod)

    # 5 Realistic Customers
    cust_specs = [
        ("RCUS-1001", "Zainab Tariq", "03001112233", "zainab.tariq@example.com", "Lahore", "House 42-B, Model Town, Lahore", 240),
        ("RCUS-1002", "Usman Raza", "03214445566", "usman.raza@example.com", "Lahore", "Apt 7, DHA Phase 5, Lahore", 135),
        ("RCUS-1003", "Ayesha Siddiqui", "03337778899", "ayesha.s@example.com", "Islamabad", "Street 9, F-8/2, Islamabad", 95),
        ("RCUS-1004", "Bilal Qureshi", "03452223344", "bilal.q@example.com", "Karachi", "Block 4, Clifton, Karachi", 45),
        ("RCUS-1005", "Maham Javed", "03128889900", "maham.j@example.com", "Lahore", "Johar Town Block G, Lahore", 0),
    ]
    cust_map = {}
    for code, name, phone, email, city, addr, pts in cust_specs:
        cobj, _ = RetailCustomer.objects.update_or_create(
            company=company,
            customer_code=code,
            defaults={
                "full_name": name,
                "phone": phone,
                "email": email,
                "city": city,
                "address": addr,
                "loyalty_points": pts,
            },
        )
        cust_map[code] = cobj

    # 6 Realistic Orders (idempotent by order_number)
    order_specs = [
        {
            "order_number": "ORD-R1001",
            "customer": cust_map["RCUS-1001"],
            "order_type": RetailOrder.TYPE_POS_WALKIN,
            "source": RetailOrder.SOURCE_POS,
            "payment_method": RetailOrder.PAY_CARD,
            "payment_status": RetailOrder.PAY_STATUS_PAID,
            "status": RetailOrder.STATUS_DELIVERED,
            "discount": Decimal("0.00"),
            "address": "",
            "notes": "Walk-in POS checkout, gift bag requested.",
            "days_ago": 0,
            "lines": [
                ("RTL-1001", "RTL-1001-M-WHT", 2),
                ("RTL-1006", None, 1),
            ],
        },
        {
            "order_number": "ORD-R1002",
            "customer": cust_map["RCUS-1002"],
            "order_type": RetailOrder.TYPE_DELIVERY,
            "source": RetailOrder.SOURCE_WHATSAPP,
            "payment_method": RetailOrder.PAY_COD,
            "payment_status": RetailOrder.PAY_STATUS_UNPAID,
            "status": RetailOrder.STATUS_CONFIRMED,
            "discount": Decimal("500.00"),
            "address": "Apt 7, DHA Phase 5, Lahore",
            "notes": "Booked via WhatsApp AI; deliver after 5 PM.",
            "days_ago": 0,
            "lines": [
                ("RTL-1004", "RTL-1004-44-BLK", 1),
            ],
        },
        {
            "order_number": "ORD-R1003",
            "customer": cust_map["RCUS-1003"],
            "order_type": RetailOrder.TYPE_DELIVERY,
            "source": RetailOrder.SOURCE_DASHBOARD,
            "payment_method": RetailOrder.PAY_ONLINE,
            "payment_status": RetailOrder.PAY_STATUS_PAID,
            "status": RetailOrder.STATUS_PACKED,
            "discount": Decimal("0.00"),
            "address": "Street 9, F-8/2, Islamabad",
            "notes": "Courier parcel ready for pickup.",
            "days_ago": 1,
            "lines": [
                ("RTL-1005", "RTL-1005-42-WHT", 1),
                ("RTL-1007", None, 1),
            ],
        },
        {
            "order_number": "ORD-R1004",
            "customer": cust_map["RCUS-1004"],
            "order_type": RetailOrder.TYPE_DELIVERY,
            "source": RetailOrder.SOURCE_WEB_AGENT,
            "payment_method": RetailOrder.PAY_COD,
            "payment_status": RetailOrder.PAY_STATUS_UNPAID,
            "status": RetailOrder.STATUS_PENDING,
            "discount": Decimal("0.00"),
            "address": "Block 4, Clifton, Karachi",
            "notes": "Placed via Website Voice Agent.",
            "days_ago": 0,
            "lines": [
                ("RTL-1003", "RTL-1003-BLK-ANC", 1),
                ("RTL-1008", None, 1),
            ],
        },
        {
            "order_number": "ORD-R1005",
            "customer": cust_map["RCUS-1001"],
            "order_type": RetailOrder.TYPE_PICKUP,
            "source": RetailOrder.SOURCE_POS,
            "payment_method": RetailOrder.PAY_CASH,
            "payment_status": RetailOrder.PAY_STATUS_PAID,
            "status": RetailOrder.STATUS_DISPATCHED,
            "discount": Decimal("200.00"),
            "address": "House 42-B, Model Town, Lahore",
            "notes": "Same-day rider dispatch.",
            "days_ago": 2,
            "lines": [
                ("RTL-1002", "RTL-1002-32-KHK", 1),
            ],
        },
        {
            "order_number": "ORD-R1006",
            "customer": cust_map["RCUS-1005"],
            "order_type": RetailOrder.TYPE_DELIVERY,
            "source": RetailOrder.SOURCE_WHATSAPP,
            "payment_method": RetailOrder.PAY_CARD,
            "payment_status": RetailOrder.PAY_STATUS_REFUNDED,
            "status": RetailOrder.STATUS_RETURNED,
            "discount": Decimal("0.00"),
            "address": "Johar Town Block G, Lahore",
            "notes": "Size L exchanged/returned cleanly with full restock.",
            "days_ago": 3,
            "lines": [
                ("RTL-1001", "RTL-1001-L-NVY", 1),
            ],
        },
    ]

    for ospec in order_specs:
        if RetailOrder.objects.filter(company=company, order_number=ospec["order_number"]).exists():
            continue
        cust = ospec["customer"]
        subtotal = Decimal("0.00")
        tax_total = Decimal("0.00")
        items_to_create = []
        for psku, vsku, qty in ospec["lines"]:
            p = prod_map[psku]
            v = var_map.get(vsku) if vsku else None
            uprice = v.price_override if (v and v.price_override is not None) else p.selling_price
            ltot = (Decimal(qty) * Decimal(uprice)).quantize(Decimal("0.01"))
            subtotal += ltot
            if p.tax_percent > 0:
                tax_total += (ltot * p.tax_percent / Decimal("100")).quantize(Decimal("0.01"))
            vlabel = ""
            if v:
                vlabel = " / ".join(x for x in (v.size, v.color, v.spec_label) if x)
            items_to_create.append({
                "product": p,
                "variant": v,
                "item_title": p.name,
                "variant_label": vlabel,
                "quantity": qty,
                "unit_price": uprice,
                "cost_price": p.cost_price,
                "line_total": ltot,
            })

        tot = max(Decimal("0.00"), (subtotal - ospec["discount"] + tax_total).quantize(Decimal("0.01")))
        paid = tot if ospec["payment_status"] == RetailOrder.PAY_STATUS_PAID else Decimal("0.00")
        ord_obj = RetailOrder.objects.create(
            company=company,
            order_number=ospec["order_number"],
            customer=cust,
            customer_name=cust.full_name,
            customer_phone=cust.phone,
            order_type=ospec["order_type"],
            source=ospec["source"],
            delivery_address=ospec["address"],
            subtotal=subtotal,
            discount_amount=ospec["discount"],
            tax_amount=tax_total,
            total_amount=tot,
            amount_paid=paid,
            payment_method=ospec["payment_method"],
            payment_status=ospec["payment_status"],
            status=ospec["status"],
            notes=ospec["notes"],
        )
        if ospec["days_ago"] > 0:
            RetailOrder.objects.filter(pk=ord_obj.pk).update(created_at=now - timedelta(days=ospec["days_ago"]))
        for li in items_to_create:
            RetailOrderItem.objects.create(order=ord_obj, **li)

        if ospec["status"] == RetailOrder.STATUS_RETURNED:
            RetailReturn.objects.get_or_create(
                company=company,
                return_number="RET-1001",
                defaults={
                    "order": ord_obj,
                    "reason": "Fit preference — customer requested full refund and sealed item restocked.",
                    "refund_amount": tot,
                    "restock_items": True,
                    "status": RetailReturn.STATUS_PROCESSED,
                },
            )

    print("=== Retail Vertical Seeded Successfully ===")
    print(f"Store:    {company.name} (business_type={company.business_type})")
    print(f"Login:    {DEMO_EMAIL}")
    print(f"Password: {DEMO_PASSWORD}")
    print(f"Products: {RetailProduct.objects.filter(company=company).count()} ({RetailVariant.objects.filter(company=company).count()} variants)")
    print(f"Customers:{RetailCustomer.objects.filter(company=company).count()}")
    print(f"Orders:   {RetailOrder.objects.filter(company=company).count()} ({RetailReturn.objects.filter(company=company).count()} returns)")


if __name__ == "__main__":
    seed()
