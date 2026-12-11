from datetime import date, timedelta
from decimal import Decimal
import hashlib
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from companies.models import CatalogItem, Company
from operations.models import (
    Customer,
    CustomerCRMProfile,
    CustomerFollowUp,
    DeveloperAPIKey,
    DispatchTicket,
    GoogleSheetConnection,
    IntegrationDeliveryLog,
    Order,
    RestaurantGuestProfile,
    StaffShift,
)

User = get_user_model()


def _inline_submit(fn, *args, **kwargs):
    fn(*args, **kwargs)
    return MagicMock()


class ModularCRM_EMS_DeveloperAPI_Tests(TestCase):
    def setUp(self):
        self.company_us = Company.objects.create(
            name="London & NY Diner US",
            business_type="restaurant",
            country="US",
            status=Company.STATUS_ACTIVE,
            payment_status=Company.PAYMENT_OK,
            subscription_status=Company.SUBSCRIPTION_ACTIVE,
        )
        self.company_gb = Company.objects.create(
            name="UK Health Clinic GB",
            business_type="clinic",
            country="GB",
            status=Company.STATUS_ACTIVE,
            payment_status=Company.PAYMENT_OK,
            subscription_status=Company.SUBSCRIPTION_ACTIVE,
        )
        self.company_pk = Company.objects.create(
            name="Lahore Kitchen PK",
            business_type="restaurant",
            country="PK",
            status=Company.STATUS_ACTIVE,
            payment_status=Company.PAYMENT_OK,
            subscription_status=Company.SUBSCRIPTION_ACTIVE,
        )

        self.owner_us = User.objects.create_user(
            username="s4_owner_us",
            email="s4_us@test.com",
            password="Password123!",
            role=User.ROLE_OWNER,
            company=self.company_us,
        )
        self.owner_gb = User.objects.create_user(
            username="s4_owner_gb",
            email="s4_gb@test.com",
            password="Password123!",
            role=User.ROLE_OWNER,
            company=self.company_gb,
        )
        self.owner_pk = User.objects.create_user(
            username="s4_owner_pk",
            email="s4_pk@test.com",
            password="Password123!",
            role=User.ROLE_OWNER,
            company=self.company_pk,
        )
        self.superadmin = User.objects.create_user(
            username="s4_superadmin",
            email="s4_sa@test.com",
            password="Password123!",
            role=User.ROLE_SUPERADMIN,
            is_superuser=True,
            is_staff=True,
        )

        self.client_us = APIClient()
        self.client_us.force_authenticate(user=self.owner_us)
        self.client_gb = APIClient()
        self.client_gb.force_authenticate(user=self.owner_gb)
        self.client_pk = APIClient()
        self.client_pk.force_authenticate(user=self.owner_pk)
        self.client_sa = APIClient()
        self.client_sa.force_authenticate(user=self.superadmin)

    def test_us_gb_crm_vip_tagging_followup_and_ems_analytics(self):
        # 1. Verify /api/accounts/me/ exposes flags & module_toggles
        me_res = self.client_us.get("/api/accounts/me/")
        self.assertEqual(me_res.status_code, 200)
        flags = me_res.data["feature_flags"]
        self.assertTrue(flags["crm_addon"])
        self.assertTrue(flags["ems_addon"])
        self.assertTrue(flags["developer_api"])
        self.assertTrue(me_res.data["module_toggles"]["crm_enabled"])
        self.assertTrue(me_res.data["module_toggles"]["ems_enabled"])

        # 2. Pricing checklist includes Modular CRM & EMS for US/GB, excludes for PK
        p_us = self.client_us.get("/api/billing/pricing-config/?country=US")
        p_pk = self.client_pk.get("/api/billing/pricing-config/?country=PK")
        self.assertIn(
            "Modular CRM & EMS Add-Ons (VIP Tags, Follow-Ups, Staff Shifts & Analytics)",
            p_us.data["plans"][0]["included_features"],
        )
        self.assertNotIn(
            "Modular CRM & EMS Add-Ons (VIP Tags, Follow-Ups, Staff Shifts & Analytics)",
            p_pk.data["plans"][0]["included_features"],
        )

        # 3. CRM VIP profile upsert + customer link + orders aggregation
        Customer.objects.create(company=self.company_us, name="Sana Tariq", phone="+14155550100")
        Order.objects.create(
            company=self.company_us,
            customer_name="Sana Tariq",
            customer_phone="+14155550100",
            subtotal=Decimal("1200.00"),
            total=Decimal("1200.00"),
            status=Order.STATUS_DELIVERED,
        )
        Order.objects.create(
            company=self.company_us,
            customer_name="Sana Tariq",
            customer_phone="+14155550100",
            subtotal=Decimal("800.00"),
            total=Decimal("800.00"),
            status=Order.STATUS_CONFIRMED,
        )

        r_prof = self.client_us.post(
            "/api/operations/crm/profiles/",
            {
                "customer_name": "Sana Tariq",
                "customer_phone": "+14155550100",
                "segment": "vip",
                "tags": ["corporate", "spicy-lover"],
                "internal_notes": "Prefers contactless dropoff",
            },
            format="json",
        )
        self.assertEqual(r_prof.status_code, 201, r_prof.content)
        prof_id = r_prof.data["id"]

        # Create overdue follow-up and complete it
        overdue_due = (timezone.now() - timedelta(hours=3)).isoformat()
        r_fu = self.client_us.post(
            "/api/operations/crm/followups/",
            {
                "crm_profile_id": prof_id,
                "title": "Confirm weekend catering order",
                "due_at": overdue_due,
                "assigned_to": "Ali",
            },
            format="json",
        )
        self.assertEqual(r_fu.status_code, 201, r_fu.content)
        self.assertTrue(r_fu.data["is_overdue"])
        fu_id = r_fu.data["id"]

        r_sum = self.client_us.get("/api/operations/crm/summary/")
        self.assertEqual(r_sum.status_code, 200)
        self.assertEqual(r_sum.data["vip_count"], 1)
        self.assertEqual(r_sum.data["pending_followups"], 1)
        self.assertEqual(r_sum.data["overdue_followups"], 1)
        self.assertEqual(r_sum.data["repeat_customers"], 1)

        r_comp = self.client_us.post(f"/api/operations/crm/followups/{fu_id}/complete/", {}, format="json")
        self.assertEqual(r_comp.status_code, 200)
        self.assertEqual(r_comp.data["status"], CustomerFollowUp.STATUS_COMPLETED)

        # 4. EMS shifts + check-in/out + real turnaround analytics
        sh_res = self.client_us.post(
            "/api/operations/ems/shifts/",
            {
                "staff_name": "Bilal Chef",
                "department": "kitchen",
                "role_label": "Head Chef",
                "shift_date": date.today().isoformat(),
                "start_time": "09:00",
                "end_time": "17:00",
            },
            format="json",
        )
        self.assertEqual(sh_res.status_code, 201)
        shift_id = sh_res.data["id"]

        ci_res = self.client_us.post(f"/api/operations/ems/shifts/{shift_id}/check-in/", {}, format="json")
        self.assertEqual(ci_res.status_code, 200)
        self.assertEqual(ci_res.data["status"], StaffShift.STATUS_ACTIVE)

        co_res = self.client_us.post(f"/api/operations/ems/shifts/{shift_id}/check-out/", {}, format="json")
        self.assertEqual(co_res.status_code, 200)
        self.assertEqual(co_res.data["status"], StaffShift.STATUS_COMPLETED)

        # Create DispatchTicket with timestamps (10m ready, 15m collected)
        base_dt = timezone.now() - timedelta(minutes=20)
        t = DispatchTicket.objects.create(
            company=self.company_us,
            ticket_code="DSP-9001",
            source_department="counter",
            target_department="kitchen",
            items_summary="1x Steak",
            status=DispatchTicket.STATUS_COLLECTED,
            ready_at=base_dt + timedelta(minutes=10),
            collected_at=base_dt + timedelta(minutes=15),
        )
        DispatchTicket.objects.filter(pk=t.pk).update(created_at=base_dt)

        ana = self.client_us.get("/api/operations/ems/analytics/")
        self.assertEqual(ana.status_code, 200)
        self.assertEqual(ana.data["completed_orders_count"], 1)
        self.assertEqual(ana.data["total_shifts_count"], 1)
        self.assertEqual(ana.data["shift_completion_rate_pct"], 100.0)
        self.assertEqual(ana.data["avg_ready_minutes"], 10.0)
        self.assertEqual(ana.data["avg_collection_minutes"], 15.0)
        self.assertEqual(len(ana.data["department_breakdown"]), 1)
        self.assertEqual(ana.data["department_breakdown"][0]["department"], "kitchen")

    def test_owner_module_toggle_on_off_enforcement(self):
        # US owner toggles CRM off -> CRM endpoints return 403 module_disabled
        tog_off = self.client_us.patch("/api/operations/modules/", {"crm_enabled": False}, format="json")
        self.assertEqual(tog_off.status_code, 200)
        self.assertFalse(tog_off.data["crm_enabled"])

        r_blocked = self.client_us.get("/api/operations/crm/summary/")
        self.assertEqual(r_blocked.status_code, 403)
        self.assertEqual(r_blocked.data.get("code"), "module_disabled")

        # EMS stays enabled
        r_ems_ok = self.client_us.get("/api/operations/ems/analytics/")
        self.assertEqual(r_ems_ok.status_code, 200)

        # Turn CRM back on -> 200
        tog_on = self.client_us.patch("/api/operations/modules/", {"crm_enabled": True}, format="json")
        self.assertEqual(tog_on.status_code, 200)
        self.assertEqual(self.client_us.get("/api/operations/crm/summary/").status_code, 200)

    def test_pk_strict_403_gating_and_superadmin_override_unlock(self):
        self.assertEqual(self.client_pk.get("/api/operations/crm/summary/").status_code, 403)
        self.assertEqual(self.client_pk.get("/api/operations/ems/analytics/").status_code, 403)
        self.assertEqual(self.client_pk.get("/api/operations/modules/").status_code, 403)

        # Even if SuperAdmin generates an API key for PK company, External API enforces developer_api=False -> 403
        pk_key_res = self.client_sa.post(
            "/api/operations/superadmin/api-keys/",
            {"company_id": self.company_pk.id, "name": "PK Blocked Key", "scopes": ["read", "write"]},
            format="json",
        )
        self.assertEqual(pk_key_res.status_code, 201)
        pk_raw_key = pk_key_res.data["raw_key"]

        ext_client = APIClient()
        ext_client.credentials(HTTP_X_API_KEY=pk_raw_key)
        self.assertEqual(ext_client.get("/api/v1/external/me/").status_code, 403)

        # SuperAdmin overrides unlock PK CRM, EMS, and Developer API
        self.company_pk.feature_overrides = {
            "crm_addon": True,
            "ems_addon": True,
            "modular_addons": True,
            "developer_api": True,
        }
        self.company_pk.save(update_fields=["feature_overrides"])

        self.assertEqual(self.client_pk.get("/api/operations/crm/summary/").status_code, 200)
        self.assertEqual(self.client_pk.get("/api/operations/ems/analytics/").status_code, 200)
        self.assertEqual(self.client_pk.get("/api/operations/modules/").status_code, 200)
        self.assertEqual(ext_client.get("/api/v1/external/me/").status_code, 200)

    @patch("operations.integrations_service._EXECUTOR.submit", side_effect=_inline_submit)
    @patch("operations.integrations_service.requests.post")
    def test_superadmin_api_keys_external_two_way_api_isolation_and_revoke(self, mock_post, _mock_submit):
        mock_post.return_value = MagicMock(status_code=200, text="ok")

        GoogleSheetConnection.objects.create(
            company=self.company_us,
            name="US External Sync Sheet",
            webhook_url="https://script.google.com/macros/s/ext-sync/exec",
            is_active=True,
        )
        CatalogItem.objects.create(
            company=self.company_us,
            name="External Burger",
            price=Decimal("450.00"),
            is_available=True,
        )
        CustomerCRMProfile.objects.create(
            company=self.company_us,
            customer_name="VIP John",
            customer_phone="+14155550199",
            segment=CustomerCRMProfile.SEGMENT_VIP,
            tags=["pos-vip"],
        )

        # Non-superadmin owner cannot create or list SuperAdmin API keys
        self.assertEqual(
            self.client_us.get(f"/api/operations/superadmin/api-keys/?company_id={self.company_us.id}").status_code,
            403,
        )
        self.assertEqual(
            self.client_us.post(
                "/api/operations/superadmin/api-keys/",
                {"company_id": self.company_us.id, "name": "Hacked"},
                format="json",
            ).status_code,
            403,
        )

        # SuperAdmin creates read+write key for Company US
        k_res = self.client_sa.post(
            "/api/operations/superadmin/api-keys/",
            {"company_id": self.company_us.id, "name": "UK POS Bridge", "scopes": ["read", "write"]},
            format="json",
        )
        self.assertEqual(k_res.status_code, 201)
        raw_key = k_res.data["raw_key"]
        key_id = k_res.data["id"]
        self.assertTrue(raw_key.startswith("rk_live_"))

        db_key = DeveloperAPIKey.objects.get(pk=key_id)
        self.assertNotEqual(db_key.key_hash, raw_key)
        self.assertEqual(db_key.key_hash, hashlib.sha256(raw_key.encode("utf-8")).hexdigest())

        ext = APIClient()
        ext.credentials(HTTP_X_API_KEY=raw_key)

        # External GET /me/, /catalog/, /customers/
        me_r = ext.get("/api/v1/external/me/")
        self.assertEqual(me_r.status_code, 200)
        self.assertEqual(me_r.data["company_id"], self.company_us.id)

        cat_r = ext.get("/api/v1/external/catalog/")
        self.assertEqual(cat_r.status_code, 200)
        self.assertEqual(cat_r.data["results"][0]["name"], "External Burger")

        cust_r = ext.get("/api/v1/external/customers/")
        self.assertEqual(cust_r.status_code, 200)
        self.assertEqual(cust_r.data["results"][0]["segment"], "vip")

        # External POST /orders/ + PATCH /orders/<id>/ triggering Step 1 sync
        with self.captureOnCommitCallbacks(execute=True):
            ord_r = ext.post(
                "/api/v1/external/orders/",
                {
                    "customer_name": "POS Walkin",
                    "customer_phone": "+14155550909",
                    "order_type": "takeaway",
                    "items": [{"name": "External Burger", "quantity": 2}],
                },
                format="json",
            )
        self.assertEqual(ord_r.status_code, 201, ord_r.content)
        self.assertEqual(ord_r.data["total"], 900.0)
        ext_order_id = ord_r.data["id"]

        with self.captureOnCommitCallbacks(execute=True):
            upd_r = ext.patch(
                f"/api/v1/external/orders/{ext_order_id}/",
                {"status": "confirmed", "notes": "Synced from external POS"},
                format="json",
            )
        self.assertEqual(upd_r.status_code, 200)
        self.assertEqual(upd_r.data["status"], "confirmed")
        self.assertTrue(
            IntegrationDeliveryLog.objects.filter(
                company=self.company_us,
                event_type="order.updated",
                status="success",
            ).exists()
        )

        # External POST + PATCH /dispatch/
        dsp_r = ext.post(
            "/api/v1/external/dispatch/",
            {
                "target_department": "kitchen",
                "items_summary": "2x External Burger",
                "order_id": ext_order_id,
            },
            format="json",
        )
        self.assertEqual(dsp_r.status_code, 201)
        dsp_id = dsp_r.data["id"]

        dsp_patch = ext.patch(
            f"/api/v1/external/dispatch/{dsp_id}/",
            {"status": "ready_for_pickup"},
            format="json",
        )
        self.assertEqual(dsp_patch.status_code, 200)
        self.assertEqual(dsp_patch.data["status"], "ready_for_pickup")

        # Tenant isolation: Company US key CANNOT read/patch Company GB records (404)
        gb_order = Order.objects.create(
            company=self.company_gb,
            customer_name="GB Patient",
            customer_phone="+442079460999",
            subtotal=Decimal("500.00"),
            total=Decimal("500.00"),
        )
        gb_dsp = DispatchTicket.objects.create(
            company=self.company_gb,
            ticket_code="DSP-GB1",
            target_department="pharmacy",
            items_summary="GB Medicine",
        )
        self.assertEqual(ext.get(f"/api/v1/external/orders/{gb_order.id}/").status_code, 404)
        self.assertEqual(
            ext.patch(f"/api/v1/external/orders/{gb_order.id}/", {"status": "confirmed"}, format="json").status_code,
            404,
        )
        self.assertEqual(ext.get(f"/api/v1/external/dispatch/{gb_dsp.id}/").status_code, 404)

        # Read-only key allows GET, blocks POST with 403
        ro_res = self.client_sa.post(
            "/api/operations/superadmin/api-keys/",
            {"company_id": self.company_us.id, "name": "Read Only Reporting", "scopes": ["read"]},
            format="json",
        )
        ro_ext = APIClient()
        ro_ext.credentials(HTTP_X_API_KEY=ro_res.data["raw_key"])
        self.assertEqual(ro_ext.get("/api/v1/external/orders/").status_code, 200)
        self.assertEqual(
            ro_ext.post(
                "/api/v1/external/dispatch/",
                {"target_department": "kitchen", "items_summary": "Denied"},
                format="json",
            ).status_code,
            403,
        )

        # Revoke US write key -> immediately rejected with 401
        rev_res = self.client_sa.post(f"/api/operations/superadmin/api-keys/{key_id}/revoke/", {}, format="json")
        self.assertEqual(rev_res.status_code, 200)
        self.assertFalse(rev_res.data["is_active"])
        self.assertEqual(ext.get("/api/v1/external/me/").status_code, 401)

    @patch("operations.integrations_service._EXECUTOR.submit", side_effect=_inline_submit)
    @patch("operations.integrations_service.requests.post")
    def test_standalone_dispatch_sheet_sends_dash_instead_of_zero(self, mock_post, _mock_submit):
        mock_post.return_value = MagicMock(status_code=200, text="ok")

        GoogleSheetConnection.objects.create(
            company=self.company_us,
            name="US Dispatch Polish Sheet",
            webhook_url="https://script.google.com/macros/s/dsp-polish/exec",
            is_active=True,
        )

        with self.captureOnCommitCallbacks(execute=True):
            standalone = DispatchTicket.objects.create(
                company=self.company_us,
                ticket_code="DSP-IND-1",
                source_department="counter",
                target_department="kitchen",
                items_summary="Internal Prep Stock",
            )
        standalone_log = IntegrationDeliveryLog.objects.filter(
            company=self.company_us,
            event_type="order.created",
            status="success",
        ).order_by("-id").first()
        s_data = standalone_log.payload_json.get("data") or standalone_log.payload_json
        self.assertEqual(s_data["record_key"], f"dispatch:{standalone.id}")
        self.assertEqual(s_data["total_amount"], "—")

        linked_order = Order.objects.create(
            company=self.company_us,
            customer_name="Bob",
            customer_phone="+14155550111",
            subtotal=Decimal("850.00"),
            total=Decimal("850.00"),
        )
        with self.captureOnCommitCallbacks(execute=True):
            linked = DispatchTicket.objects.create(
                company=self.company_us,
                ticket_code="DSP-ORD-1",
                source_department="counter",
                target_department="kitchen",
                order=linked_order,
                items_summary="Linked Order Prep",
            )
        linked_log = IntegrationDeliveryLog.objects.filter(
            company=self.company_us,
            event_type="order.created",
            status="success",
        ).order_by("-id").first()
        l_data = linked_log.payload_json.get("data") or linked_log.payload_json
        self.assertEqual(l_data["record_key"], f"dispatch:{linked.id}")
        self.assertEqual(l_data["total_amount"], 850.0)

    def test_crm_directory_auto_lists_existing_customers_and_promotes_to_vip(self):
        # Create an existing Customer with 2 Orders AND an order-only customer, with ZERO CustomerCRMProfile rows
        cust = Customer.objects.create(
            company=self.company_us,
            name="Rubaisa Munir",
            phone="+14155550777",
        )
        Order.objects.create(
            company=self.company_us,
            customer_name="Rubaisa Munir",
            customer_phone="+14155550777",
            subtotal=Decimal("1200.00"),
            total=Decimal("1200.00"),
            status=Order.STATUS_DELIVERED,
        )
        Order.objects.create(
            company=self.company_us,
            customer_name="Rubaisa Munir",
            customer_phone="+14155550777",
            subtotal=Decimal("800.00"),
            total=Decimal("800.00"),
            status=Order.STATUS_CONFIRMED,
        )
        Order.objects.create(
            company=self.company_us,
            customer_name="Asim",
            customer_phone="+14155550888",
            subtotal=Decimal("650.00"),
            total=Decimal("650.00"),
            status=Order.STATUS_NEW,
        )
        self.assertEqual(CustomerCRMProfile.objects.filter(company=self.company_us).count(), 0)

        # Directory automatically lists both existing customers without manual re-entry
        dir_res = self.client_us.get("/api/operations/crm/profiles/")
        self.assertEqual(dir_res.status_code, 200)
        rows = dir_res.data["results"]
        self.assertEqual(len(rows), 2)

        by_phone = {r["customer_phone"]: r for r in rows}
        rubaisa_row = by_phone["+14155550777"]
        self.assertIsNone(rubaisa_row["id"])
        self.assertEqual(rubaisa_row["customer_id"], cust.id)
        self.assertEqual(rubaisa_row["segment"], "regular")
        self.assertEqual(rubaisa_row["orders_count"], 2)
        self.assertEqual(rubaisa_row["total_spend"], 2000.0)
        self.assertIsNotNone(rubaisa_row["last_order_at"])

        asim_row = by_phone["+14155550888"]
        self.assertEqual(asim_row["customer_name"], "Asim")
        self.assertEqual(asim_row["orders_count"], 1)
        self.assertEqual(asim_row["total_spend"], 650.0)

        # Promote existing customer to VIP via 1-click upsert (without creating duplicate rows)
        promote_res = self.client_us.post(
            "/api/operations/crm/profiles/",
            {
                "customer_id": cust.id,
                "customer_name": "Rubaisa Munir",
                "customer_phone": "+14155550777",
                "segment": "vip",
            },
            format="json",
        )
        self.assertIn(promote_res.status_code, (200, 201))
        self.assertEqual(promote_res.data["segment"], "vip")
        self.assertEqual(promote_res.data["orders_count"], 2)

        all_after = self.client_us.get("/api/operations/crm/profiles/")
        self.assertEqual(len(all_after.data["results"]), 2)
        vip_only = self.client_us.get("/api/operations/crm/profiles/?segment=vip")
        self.assertEqual(len(vip_only.data["results"]), 1)
        self.assertEqual(vip_only.data["results"][0]["customer_name"], "Rubaisa Munir")

        sum_res = self.client_us.get("/api/operations/crm/summary/")
        self.assertEqual(sum_res.status_code, 200)
        self.assertEqual(sum_res.data["vip_count"], 1)
        self.assertEqual(sum_res.data["total_customers"], 2)

        # Placeholder "Customer" with 0 orders is excluded; RestaurantGuestProfile(is_vip_override=True) auto-reflects as VIP
        Customer.objects.create(company=self.company_us, name="Customer", phone="+14155550000")
        guest_vip = RestaurantGuestProfile.objects.create(
            company=self.company_us,
            phone="+14155550999",
            display_phone="+14155550999",
            name="Zara Hayat",
            is_vip_override=True,
            dietary_notes="No peanuts",
            tags=["spice-lover"],
        )
        dir_with_guest = self.client_us.get("/api/operations/crm/profiles/")
        self.assertEqual(dir_with_guest.status_code, 200)
        phones_listed = {r["customer_phone"]: r for r in dir_with_guest.data["results"]}
        self.assertNotIn("+14155550000", phones_listed)
        self.assertIn("+14155550999", phones_listed)
        self.assertEqual(phones_listed["+14155550999"]["segment"], "vip")
        self.assertEqual(phones_listed["+14155550999"]["internal_notes"], "No peanuts")

        # Toggling that guest back to Regular via POST /profiles/ syncs RestaurantGuestProfile.is_vip_override=False
        demote_res = self.client_us.post(
            "/api/operations/crm/profiles/",
            {"customer_name": "Zara Hayat", "customer_phone": "+14155550999", "segment": "regular"},
            format="json",
        )
        self.assertIn(demote_res.status_code, (200, 201))
        guest_vip.refresh_from_db()
        self.assertFalse(guest_vip.is_vip_override)
