"""
Idempotent Demo Seeder for Grocery / Supermarket Vertical: FreshBasket Mart.
Run: python ridesai_backend/seed_grocery_data.py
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
    GroceryCustomer,
    GroceryOrder,
    GroceryOrderItem,
    GroceryProduct,
)

DEMO_EMAIL = "owner@freshbasketmart.pk"
DEMO_USERNAME = "freshbasket_owner"
DEMO_PASSWORD = "Grocery123!"
DEMO_COMPANY_NAME = "FreshBasket Mart"


def seed():
    now = timezone.now()
    today = timezone.localdate()

    company, created = Company.objects.get_or_create(
        name=DEMO_COMPANY_NAME,
        defaults={
            "business_type": "grocery",
            "status": Company.STATUS_ACTIVE,
            "payment_status": Company.PAYMENT_OK,
            "subscription_status": Company.SUBSCRIPTION_ACTIVE,
            "is_manual_override": True,
            "is_approved": True,
            "agent_enabled": True,
            "phone": "+92-300-7776600",
            "address": "Plot 8, Commercial Market, Phase 4 DHA, Lahore",
        },
    )
    if not created:
        company.business_type = "grocery"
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
            "first_name": "Salman",
            "last_name": "Tariq",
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

    # 10 Realistic Grocery Items (decimal kg/liter + low stock + perishables expiring soon)
    item_specs = [
        {
            "sku": "GRC-1001",
            "name": "Fresh Tomatoes",
            "brand": "FarmDirect",
            "category": GroceryProduct.CAT_PRODUCE,
            "unit": GroceryProduct.UNIT_KG,
            "cost_price": Decimal("140.00"),
            "selling_price": Decimal("190.00"),
            "stock_qty": Decimal("18.500"),
            "low_stock_threshold": Decimal("5.000"),
            "is_perishable": True,
            "expiry_date": today + timedelta(days=3),
            "aisle_location": "Aisle 1 - Produce",
            "barcode": "896100010011",
        },
        {
            "sku": "GRC-1002",
            "name": "Red Onions",
            "brand": "FarmDirect",
            "category": GroceryProduct.CAT_PRODUCE,
            "unit": GroceryProduct.UNIT_KG,
            "cost_price": Decimal("110.00"),
            "selling_price": Decimal("150.00"),
            "stock_qty": Decimal("32.000"),
            "low_stock_threshold": Decimal("8.000"),
            "is_perishable": True,
            "expiry_date": today + timedelta(days=14),
            "aisle_location": "Aisle 1 - Produce",
            "barcode": "896100010022",
        },
        {
            "sku": "GRC-1003",
            "name": "Olper's Full Cream Milk 1L",
            "brand": "Olper's",
            "category": GroceryProduct.CAT_DAIRY_EGGS,
            "unit": GroceryProduct.UNIT_LITER,
            "cost_price": Decimal("285.00"),
            "selling_price": Decimal("330.00"),
            "stock_qty": Decimal("4.000"),  # Low stock (< threshold 10) + expiring soon
            "low_stock_threshold": Decimal("10.000"),
            "is_perishable": True,
            "expiry_date": today + timedelta(days=5),
            "aisle_location": "Chiller 2 - Dairy",
            "barcode": "896100010033",
        },
        {
            "sku": "GRC-1004",
            "name": "Farm Fresh Eggs",
            "brand": "K&Ns Organic",
            "category": GroceryProduct.CAT_DAIRY_EGGS,
            "unit": GroceryProduct.UNIT_DOZEN,
            "cost_price": Decimal("320.00"),
            "selling_price": Decimal("390.00"),
            "stock_qty": Decimal("14.000"),
            "low_stock_threshold": Decimal("5.000"),
            "is_perishable": True,
            "expiry_date": today + timedelta(days=10),
            "aisle_location": "Chiller 2 - Dairy",
            "barcode": "896100010044",
        },
        {
            "sku": "GRC-1005",
            "name": "Fresh Boneless Chicken Breast",
            "brand": "FreshCut",
            "category": GroceryProduct.CAT_MEAT_POULTRY,
            "unit": GroceryProduct.UNIT_KG,
            "cost_price": Decimal("890.00"),
            "selling_price": Decimal("1080.00"),
            "stock_qty": Decimal("8.500"),
            "low_stock_threshold": Decimal("4.000"),
            "is_perishable": True,
            "expiry_date": today + timedelta(days=2),
            "aisle_location": "Meat Counter 1",
            "barcode": "896100010055",
        },
        {
            "sku": "GRC-1006",
            "name": "Dawn Large Milky Bread",
            "brand": "Dawn",
            "category": GroceryProduct.CAT_BAKERY,
            "unit": GroceryProduct.UNIT_PACK,
            "cost_price": Decimal("165.00"),
            "selling_price": Decimal("210.00"),
            "stock_qty": Decimal("3.000"),  # Low stock (< threshold 6) + expiring soon
            "low_stock_threshold": Decimal("6.000"),
            "is_perishable": True,
            "expiry_date": today + timedelta(days=4),
            "aisle_location": "Bakery Rack B",
            "barcode": "896100010066",
        },
        {
            "sku": "GRC-1007",
            "name": "Chakki Atta 10kg Bag",
            "brand": "Sunridge",
            "category": GroceryProduct.CAT_PANTRY,
            "unit": GroceryProduct.UNIT_PACK,
            "cost_price": Decimal("1380.00"),
            "selling_price": Decimal("1580.00"),
            "stock_qty": Decimal("22.000"),
            "low_stock_threshold": Decimal("5.000"),
            "is_perishable": False,
            "expiry_date": None,
            "aisle_location": "Aisle 4 - Staples",
            "barcode": "896100010077",
        },
        {
            "sku": "GRC-1008",
            "name": "Guard Super Basmati Rice",
            "brand": "Guard",
            "category": GroceryProduct.CAT_PANTRY,
            "unit": GroceryProduct.UNIT_KG,
            "cost_price": Decimal("310.00"),
            "selling_price": Decimal("395.00"),
            "stock_qty": Decimal("45.000"),
            "low_stock_threshold": Decimal("10.000"),
            "is_perishable": False,
            "expiry_date": None,
            "aisle_location": "Aisle 4 - Staples",
            "barcode": "896100010088",
        },
        {
            "sku": "GRC-1009",
            "name": "Tapal Danedar Tea 900g",
            "brand": "Tapal",
            "category": GroceryProduct.CAT_BEVERAGES,
            "unit": GroceryProduct.UNIT_PACK,
            "cost_price": Decimal("1320.00"),
            "selling_price": Decimal("1550.00"),
            "stock_qty": Decimal("12.000"),
            "low_stock_threshold": Decimal("4.000"),
            "is_perishable": False,
            "expiry_date": None,
            "aisle_location": "Aisle 5 - Beverages",
            "barcode": "896100010099",
        },
        {
            "sku": "GRC-1010",
            "name": "Surf Excel Washing Powder 1kg",
            "brand": "Surf Excel",
            "category": GroceryProduct.CAT_HOUSEHOLD,
            "unit": GroceryProduct.UNIT_PACK,
            "cost_price": Decimal("480.00"),
            "selling_price": Decimal("590.00"),
            "stock_qty": Decimal("16.000"),
            "low_stock_threshold": Decimal("5.000"),
            "is_perishable": False,
            "expiry_date": None,
            "aisle_location": "Aisle 7 - Household",
            "barcode": "896100010105",
        },
    ]

    prod_map = {}
    for spec in item_specs:
        prod, _ = GroceryProduct.objects.update_or_create(
            company=company,
            sku=spec["sku"],
            defaults={**spec, "is_active": True},
        )
        prod_map[spec["sku"]] = prod

    # 5 Household Customers
    cust_specs = [
        ("GCUS-1001", "Mrs. Saima Imran", "03001234001", "DHA Phase 4", "House 112-A, Street 6, DHA Phase 4, Lahore", 42),
        ("GCUS-1002", "Kamran Siddiqui", "03215556002", "Model Town", "44-K Block, Model Town, Lahore", 28),
        ("GCUS-1003", "Nadia Farooq", "03339997003", "Gulberg III", "Flat 302, Noor Residency, Gulberg III, Lahore", 18),
        ("GCUS-1004", "Ahsan Raza", "03458888004", "Johar Town", "House 19, G1 Block, Johar Town, Lahore", 15),
        ("GCUS-1005", "Farhana Khalid", "03127779005", "Cavalry Ground", "House 55, Cavalry Ground, Lahore", 9),
    ]
    cust_map = {}
    for code, name, phone, area, addr, pts in cust_specs:
        cobj, _ = GroceryCustomer.objects.update_or_create(
            company=company,
            customer_code=code,
            defaults={
                "full_name": name,
                "phone": phone,
                "area_sector": area,
                "delivery_address": addr,
                "loyalty_points": pts,
            },
        )
        cust_map[code] = cobj

    # 6 Realistic Grocery Orders
    order_specs = [
        {
            "order_number": "ORD-G1001",
            "customer": cust_map["GCUS-1001"],
            "order_type": GroceryOrder.TYPE_POS_WALKIN,
            "source": GroceryOrder.SOURCE_POS,
            "delivery_slot": GroceryOrder.SLOT_WALKIN,
            "delivery_address": "",
            "discount": Decimal("0.00"),
            "delivery_fee": Decimal("0.00"),
            "payment_method": GroceryOrder.PAY_CASH,
            "payment_status": GroceryOrder.PAY_STATUS_PAID,
            "status": GroceryOrder.STATUS_DELIVERED,
            "notes": "Morning walk-in basket checkout.",
            "days_ago": 0,
            "lines": [
                ("GRC-1001", Decimal("1.500")),
                ("GRC-1007", Decimal("1.000")),
                ("GRC-1004", Decimal("2.000")),
            ],
        },
        {
            "order_number": "ORD-G1002",
            "customer": cust_map["GCUS-1002"],
            "order_type": GroceryOrder.TYPE_DELIVERY,
            "source": GroceryOrder.SOURCE_WHATSAPP,
            "delivery_slot": GroceryOrder.SLOT_EXPRESS,
            "delivery_address": "44-K Block, Model Town, Lahore",
            "discount": Decimal("100.00"),
            "delivery_fee": Decimal("150.00"),
            "payment_method": GroceryOrder.PAY_COD,
            "payment_status": GroceryOrder.PAY_STATUS_UNPAID,
            "status": GroceryOrder.STATUS_OUT_FOR_DELIVERY,
            "notes": "Express 45-min WhatsApp order.",
            "days_ago": 0,
            "lines": [
                ("GRC-1005", Decimal("1.250")),
                ("GRC-1003", Decimal("2.000")),
                ("GRC-1006", Decimal("1.000")),
            ],
        },
        {
            "order_number": "ORD-G1003",
            "customer": cust_map["GCUS-1003"],
            "order_type": GroceryOrder.TYPE_DELIVERY,
            "source": GroceryOrder.SOURCE_WEB_AGENT,
            "delivery_slot": GroceryOrder.SLOT_EVENING,
            "delivery_address": "Flat 302, Noor Residency, Gulberg III, Lahore",
            "discount": Decimal("0.00"),
            "delivery_fee": Decimal("120.00"),
            "payment_method": GroceryOrder.PAY_ONLINE,
            "payment_status": GroceryOrder.PAY_STATUS_PAID,
            "status": GroceryOrder.STATUS_PACKING,
            "notes": "Deliver between 6 PM and 7 PM.",
            "days_ago": 0,
            "lines": [
                ("GRC-1008", Decimal("5.000")),
                ("GRC-1009", Decimal("1.000")),
            ],
        },
        {
            "order_number": "ORD-G1004",
            "customer": cust_map["GCUS-1004"],
            "order_type": GroceryOrder.TYPE_DELIVERY,
            "source": GroceryOrder.SOURCE_WHATSAPP,
            "delivery_slot": GroceryOrder.SLOT_MORNING,
            "delivery_address": "House 19, G1 Block, Johar Town, Lahore",
            "discount": Decimal("0.00"),
            "delivery_fee": Decimal("100.00"),
            "payment_method": GroceryOrder.PAY_CREDIT,
            "payment_status": GroceryOrder.PAY_STATUS_UNPAID,
            "status": GroceryOrder.STATUS_DELIVERED,
            "notes": "Monthly household khata account.",
            "days_ago": 1,
            "lines": [
                ("GRC-1007", Decimal("2.000")),
                ("GRC-1010", Decimal("2.000")),
                ("GRC-1002", Decimal("3.000")),
            ],
        },
        {
            "order_number": "ORD-G1005",
            "customer": cust_map["GCUS-1005"],
            "order_type": GroceryOrder.TYPE_PICKUP,
            "source": GroceryOrder.SOURCE_DASHBOARD,
            "delivery_slot": GroceryOrder.SLOT_AFTERNOON,
            "delivery_address": "",
            "discount": Decimal("0.00"),
            "delivery_fee": Decimal("0.00"),
            "payment_method": GroceryOrder.PAY_CARD,
            "payment_status": GroceryOrder.PAY_STATUS_PAID,
            "status": GroceryOrder.STATUS_CONFIRMED,
            "notes": "Customer collecting from mart counter at 3 PM.",
            "days_ago": 0,
            "lines": [
                ("GRC-1004", Decimal("1.000")),
                ("GRC-1009", Decimal("1.000")),
            ],
        },
        {
            "order_number": "ORD-G1006",
            "customer": cust_map["GCUS-1001"],
            "order_type": GroceryOrder.TYPE_DELIVERY,
            "source": GroceryOrder.SOURCE_POS,
            "delivery_slot": GroceryOrder.SLOT_EXPRESS,
            "delivery_address": "House 112-A, Street 6, DHA Phase 4, Lahore",
            "discount": Decimal("0.00"),
            "delivery_fee": Decimal("150.00"),
            "payment_method": GroceryOrder.PAY_CASH,
            "payment_status": GroceryOrder.PAY_STATUS_PAID,
            "status": GroceryOrder.STATUS_DELIVERED,
            "notes": "Delivered & settled in cash.",
            "days_ago": 2,
            "lines": [
                ("GRC-1008", Decimal("2.500")),
                ("GRC-1001", Decimal("2.000")),
            ],
        },
    ]

    for ospec in order_specs:
        if GroceryOrder.objects.filter(company=company, order_number=ospec["order_number"]).exists():
            continue
        cust = ospec["customer"]
        subtotal = Decimal("0.00")
        lines = []
        for sku, qty in ospec["lines"]:
            p = prod_map[sku]
            ltot = (qty * p.selling_price).quantize(Decimal("0.01"))
            subtotal += ltot
            lines.append({
                "product": p,
                "item_name": p.name,
                "unit": p.unit,
                "quantity": qty,
                "unit_price": p.selling_price,
                "cost_price": p.cost_price,
                "line_total": ltot,
            })

        total = max(Decimal("0.00"), (subtotal - ospec["discount"] + ospec["delivery_fee"]).quantize(Decimal("0.01")))
        paid = total if ospec["payment_status"] == GroceryOrder.PAY_STATUS_PAID else Decimal("0.00")
        ord_obj = GroceryOrder.objects.create(
            company=company,
            order_number=ospec["order_number"],
            customer=cust,
            customer_name=cust.full_name,
            customer_phone=cust.phone,
            order_type=ospec["order_type"],
            source=ospec["source"],
            delivery_slot=ospec["delivery_slot"],
            delivery_address=ospec["delivery_address"],
            subtotal=subtotal,
            discount_amount=ospec["discount"],
            delivery_fee=ospec["delivery_fee"],
            total_amount=total,
            amount_paid=paid,
            payment_method=ospec["payment_method"],
            payment_status=ospec["payment_status"],
            status=ospec["status"],
            notes=ospec["notes"],
        )
        if ospec["days_ago"] > 0:
            GroceryOrder.objects.filter(pk=ord_obj.pk).update(created_at=now - timedelta(days=ospec["days_ago"]))
        for li in lines:
            GroceryOrderItem.objects.create(order=ord_obj, **li)

    print("=== Grocery Vertical Seeded Successfully ===")
    print(f"Mart:      {company.name} (business_type={company.business_type})")
    print(f"Login:     {DEMO_EMAIL}")
    print(f"Password:  {DEMO_PASSWORD}")
    print(f"Products:  {GroceryProduct.objects.filter(company=company).count()}")
    print(f"Customers: {GroceryCustomer.objects.filter(company=company).count()}")
    print(f"Orders:    {GroceryOrder.objects.filter(company=company).count()}")


if __name__ == "__main__":
    seed()
