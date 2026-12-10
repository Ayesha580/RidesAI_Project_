from datetime import date, time
from decimal import Decimal
import hashlib
import hmac
import json
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from rest_framework.test import APIClient

from companies.models import Company
from operations.integrations_service import (
    compute_webhook_signature,
    verify_webhook_signature,
)
from operations.models import (
    ClinicAppointment,
    ClinicDoctor,
    ClinicPatient,
    DepartmentWebhook,
    GoogleSheetConnection,
    GroceryCustomer,
    GroceryOrder,
    IntegrationDeliveryLog,
    Order,
    PharmacyOrder,
    RetailOrder,
)

User = get_user_model()


class IntegrationSheetsAndWebhooksTests(TestCase):
    def setUp(self):
        self.company_a = Company.objects.create(
            name="Alpha MultiMart",
            business_type="restaurant",
            status=Company.STATUS_ACTIVE,
            payment_status=Company.PAYMENT_OK,
            subscription_status=Company.SUBSCRIPTION_ACTIVE,
        )
        self.company_b = Company.objects.create(
            name="Beta Clinic Store",
            business_type="clinic",
            status=Company.STATUS_ACTIVE,
            payment_status=Company.PAYMENT_OK,
            subscription_status=Company.SUBSCRIPTION_ACTIVE,
        )
        self.owner_a = User.objects.create_user(
            username="int_owner_a",
            email="int_a@test.com",
            password="Password123!",
            role=User.ROLE_OWNER,
            company=self.company_a,
        )
        self.staff_a = User.objects.create_user(
            username="int_staff_a",
            email="int_staff_a@test.com",
            password="Password123!",
            role=User.ROLE_STAFF,
            company=self.company_a,
        )
        self.owner_b = User.objects.create_user(
            username="int_owner_b",
            email="int_b@test.com",
            password="Password123!",
            role=User.ROLE_OWNER,
            company=self.company_b,
        )

        self.client_a = APIClient()
        self.client_a.force_authenticate(user=self.owner_a)
        self.client_staff_a = APIClient()
        self.client_staff_a.force_authenticate(user=self.staff_a)
        self.client_b = APIClient()
        self.client_b.force_authenticate(user=self.owner_b)

    def test_script_guide_and_local_test_receiver(self):
        guide = self.client_a.get("/api/operations/integrations/sheets/script/")
        self.assertEqual(guide.status_code, 200)
        self.assertIn("function doPost(e)", guide.json()["script"])
        self.assertGreaterEqual(len(guide.json()["instructions"]), 5)

        anon = APIClient()
        rx = anon.post(
            "/api/operations/integrations/test-receiver/",
            {"event": "integration.test", "data": {"order_code": "ORD-1"}},
            format="json",
            HTTP_X_RIDES_SIGNATURE="sha256=abc123",
            HTTP_X_RIDES_EVENT="integration.test",
            HTTP_X_RIDES_TIMESTAMP="2026-12-08T10:00:00Z",
        )
        self.assertEqual(rx.status_code, 200)
        self.assertTrue(rx.json()["received"])
        self.assertTrue(rx.json()["signature_present"])
        self.assertEqual(rx.json()["event"], "integration.test")

    @patch("operations.integrations_service.requests.post")
    def test_sheet_and_webhook_crud_test_and_tenant_isolation(self, mock_post):
        mock_post.return_value = MagicMock(status_code=200, text='{"ok":true}')

        # Staff user cannot access owner-only integrations endpoints
        self.assertEqual(self.client_staff_a.get("/api/operations/integrations/sheets/").status_code, 403)

        # Create GoogleSheetConnection as Owner A
        sh_res = self.client_a.post(
            "/api/operations/integrations/sheets/",
            {
                "name": "Main Ops Sheet",
                "webhook_url": "https://script.google.com/macros/s/demo-exec-id/exec",
                "orders_sheet_name": "LiveOrders",
                "customers_sheet_name": "CustomerRecords",
            },
            format="json",
        )
        self.assertEqual(sh_res.status_code, 201)
        sheet_id = sh_res.json()["id"]

        # Create DepartmentWebhook as Owner A (secret auto-generated with whsec_ prefix)
        wh_res = self.client_a.post(
            "/api/operations/integrations/webhooks/",
            {
                "name": "Kitchen POS Receiver",
                "department": "restaurant",
                "target_url": "https://pos.example.com/webhooks/rides",
            },
            format="json",
        )
        self.assertEqual(wh_res.status_code, 201)
        hook_data = wh_res.json()
        hook_id = hook_data["id"]
        self.assertTrue(hook_data["signing_secret"].startswith("whsec_"))

        # Test Google Sheet sync
        test_sh = self.client_a.post(f"/api/operations/integrations/sheets/{sheet_id}/test/")
        self.assertEqual(test_sh.status_code, 200)
        self.assertEqual(test_sh.json()["log"]["status"], "success")
        self.assertEqual(test_sh.json()["log"]["integration_type"], "google_sheet")

        # Test Webhook delivery & verify HMAC-SHA256 signature matches exact wire body
        test_wh = self.client_a.post(f"/api/operations/integrations/webhooks/{hook_id}/test/")
        self.assertEqual(test_wh.status_code, 200)
        self.assertEqual(test_wh.json()["log"]["status"], "success")
        _, post_kwargs = mock_post.call_args
        sent_body = post_kwargs["data"]
        sent_sig = post_kwargs["headers"]["X-Rides-Signature"]
        expected_sig = f"sha256={hmac.new(hook_data['signing_secret'].encode('utf-8'), sent_body, hashlib.sha256).hexdigest()}"
        self.assertEqual(sent_sig, expected_sig)
        self.assertTrue(verify_webhook_signature(hook_data["signing_secret"], sent_body, sent_sig))

        # Pause/Resume PATCH
        patch_sh = self.client_a.patch(
            f"/api/operations/integrations/sheets/{sheet_id}/",
            {"is_active": False},
            format="json",
        )
        self.assertEqual(patch_sh.status_code, 200)
        self.assertFalse(patch_sh.json()["is_active"])

        # Strict tenant isolation: Owner B sees 0 A records and gets 404 on mutate/test/retry
        self.assertEqual(self.client_b.get("/api/operations/integrations/sheets/").json()["results"], [])
        self.assertEqual(self.client_b.get("/api/operations/integrations/webhooks/").json()["results"], [])
        self.assertEqual(self.client_b.get("/api/operations/integrations/logs/").json()["results"], [])

        log_id = test_wh.json()["log"]["id"]
        self.assertEqual(self.client_b.patch(f"/api/operations/integrations/sheets/{sheet_id}/", {"is_active": True}, format="json").status_code, 404)
        self.assertEqual(self.client_b.delete(f"/api/operations/integrations/sheets/{sheet_id}/").status_code, 404)
        self.assertEqual(self.client_b.post(f"/api/operations/integrations/sheets/{sheet_id}/test/").status_code, 404)
        self.assertEqual(self.client_b.patch(f"/api/operations/integrations/webhooks/{hook_id}/", {"is_active": False}, format="json").status_code, 404)
        self.assertEqual(self.client_b.delete(f"/api/operations/integrations/webhooks/{hook_id}/").status_code, 404)
        self.assertEqual(self.client_b.post(f"/api/operations/integrations/webhooks/{hook_id}/test/").status_code, 404)
        self.assertEqual(self.client_b.post(f"/api/operations/integrations/logs/{log_id}/retry/").status_code, 404)

        # Retry endpoint creates a new log entry for Owner A
        retry_res = self.client_a.post(f"/api/operations/integrations/logs/{log_id}/retry/")
        self.assertEqual(retry_res.status_code, 200)
        self.assertNotEqual(retry_res.json()["log"]["id"], log_id)
        self.assertEqual(retry_res.json()["log"]["status"], "success")

        # Filter logs
        wh_logs = self.client_a.get("/api/operations/integrations/logs/?integration_type=webhook&status=success")
        self.assertEqual(wh_logs.status_code, 200)
        self.assertEqual(wh_logs.json()["count"], 2)

        # Delete
        self.assertEqual(self.client_a.delete(f"/api/operations/integrations/sheets/{sheet_id}/").status_code, 204)
        self.assertEqual(self.client_a.delete(f"/api/operations/integrations/webhooks/{hook_id}/").status_code, 204)

    @patch("operations.integrations_service._EXECUTOR.submit")
    @patch("operations.integrations_service.requests.post")
    def test_vertical_signals_dispatch_and_fail_open_on_remote_500_or_timeout(self, mock_post, mock_submit):
        # Execute executor submissions synchronously in test so assertions are deterministic
        mock_submit.side_effect = lambda fn, *args, **kwargs: fn(*args, **kwargs)
        mock_post.return_value = MagicMock(status_code=200, text='{"ok":true}')

        GoogleSheetConnection.objects.create(
            company=self.company_a,
            name="Live Ops Sheet",
            webhook_url="https://script.google.com/macros/s/live/exec",
            is_active=True,
        )
        DepartmentWebhook.objects.create(
            company=self.company_a,
            name="All Dept ERP",
            department="all",
            target_url="https://erp.example.com/hook",
            is_active=True,
        )

        # 1. Restaurant Order + Pharmacy Order + Retail Order + Grocery Order + GroceryCustomer
        with self.captureOnCommitCallbacks(execute=True):
            Order.objects.create(
                company=self.company_a,
                customer_name="Ali Raza",
                customer_phone="03001112233",
                total=Decimal("850.00"),
                status=Order.STATUS_CONFIRMED,
            )
            PharmacyOrder.objects.create(
                company=self.company_a,
                order_number="PH-1001",
                customer_name="Sana Tariq",
                customer_phone="03211112233",
                total_amount=Decimal("420.00"),
            )
            RetailOrder.objects.create(
                company=self.company_a,
                order_number="RET-1001",
                customer_name="Bilal Ahmed",
                customer_phone="03331112233",
                total_amount=Decimal("2500.00"),
            )
            GroceryOrder.objects.create(
                company=self.company_a,
                order_number="GRC-1001",
                customer_name="Hina Noor",
                customer_phone="03451112233",
                total_amount=Decimal("640.00"),
            )
            GroceryCustomer.objects.create(
                company=self.company_a,
                customer_code="GCUS-1001",
                full_name="Hina Noor",
                phone="03451112233",
            )

        # 5 events x 2 targets (1 sheet + 1 webhook) = 10 success logs
        self.assertEqual(
            IntegrationDeliveryLog.objects.filter(company=self.company_a, status="success").count(),
            10,
        )

        # Company B remains completely isolated (0 logs)
        self.assertEqual(IntegrationDeliveryLog.objects.filter(company=self.company_b).count(), 0)

        # 2. Clinic signal on Company B (and verify remote HTTP 500 + Timeout never breaks DB writes!)
        GoogleSheetConnection.objects.create(
            company=self.company_b,
            name="Clinic Sheet",
            webhook_url="https://script.google.com/macros/s/clinic/exec",
            is_active=True,
        )
        doc_b = ClinicDoctor.objects.create(
            company=self.company_b,
            full_name="Dr. Sara Khan",
            specialization="General Physician",
        )

        # Remote HTTP 500 error
        mock_post.return_value = MagicMock(status_code=500, text="Internal Server Error")
        with self.captureOnCommitCallbacks(execute=True):
            pat_b = ClinicPatient.objects.create(
                company=self.company_b,
                patient_code="CPAT-1001",
                full_name="Zainab Malik",
                phone="03009998877",
            )
        self.assertTrue(ClinicPatient.objects.filter(pk=pat_b.id).exists())
        failed_500 = IntegrationDeliveryLog.objects.filter(company=self.company_b, status="failed").first()
        self.assertIsNotNone(failed_500)
        self.assertEqual(failed_500.http_status, 500)
        self.assertEqual(failed_500.event_type, "customer.upserted")

        # Remote network exception / timeout
        mock_post.side_effect = TimeoutError("Simulated network timeout")
        with self.captureOnCommitCallbacks(execute=True):
            appt_b = ClinicAppointment.objects.create(
                company=self.company_b,
                doctor=doc_b,
                patient=pat_b,
                patient_name="Zainab Malik",
                patient_phone="03009998877",
                appointment_date=date(2026, 12, 9),
                appointment_time=time(10, 30),
                token_number=1,
                fee=Decimal("1500.00"),
            )
        self.assertTrue(ClinicAppointment.objects.filter(pk=appt_b.id).exists())
        failed_logs_b = list(IntegrationDeliveryLog.objects.filter(company=self.company_b, status="failed").order_by("-id"))
        self.assertEqual(len(failed_logs_b), 2)
        self.assertIn("timeout", failed_logs_b[0].error_message.lower())
        self.assertEqual(failed_logs_b[0].event_type, "order.created")

        # Test HMAC deterministic helper
        raw = b'{"hello":"world"}'
        sig = compute_webhook_signature("whsec_secret", raw)
        self.assertTrue(verify_webhook_signature("whsec_secret", raw, sig))
        self.assertFalse(verify_webhook_signature("whsec_other", raw, sig))


class RegionalFeatureGatingAndPricingTests(TestCase):
    def setUp(self):
        self.us_co = Company.objects.create(
            name="Manhattan Eats US",
            country=Company.COUNTRY_US,
            business_type="restaurant",
            status=Company.STATUS_ACTIVE,
            payment_status=Company.PAYMENT_OK,
            subscription_status=Company.SUBSCRIPTION_ACTIVE,
        )
        self.gb_co = Company.objects.create(
            name="London Clinic UK",
            country=Company.COUNTRY_GB,
            business_type="clinic",
            status=Company.STATUS_ACTIVE,
            payment_status=Company.PAYMENT_OK,
            subscription_status=Company.SUBSCRIPTION_ACTIVE,
        )
        self.pk_co = Company.objects.create(
            name="Lahore Spice PK",
            country=Company.COUNTRY_PK,
            business_type="restaurant",
            status=Company.STATUS_ACTIVE,
            payment_status=Company.PAYMENT_OK,
            subscription_status=Company.SUBSCRIPTION_ACTIVE,
        )
        self.us_owner = User.objects.create_user(
            username="reg_us_owner", email="us@test.com", password="Password123!",
            role=User.ROLE_OWNER, company=self.us_co,
        )
        self.gb_owner = User.objects.create_user(
            username="reg_gb_owner", email="gb@test.com", password="Password123!",
            role=User.ROLE_OWNER, company=self.gb_co,
        )
        self.pk_owner = User.objects.create_user(
            username="reg_pk_owner", email="pk@test.com", password="Password123!",
            role=User.ROLE_OWNER, company=self.pk_co,
        )
        self.superadmin = User.objects.create_superuser(
            username="reg_superadmin", email="super@ridesai.test", password="Password123!",
        )

        self.us_client = APIClient()
        self.us_client.force_authenticate(user=self.us_owner)
        self.gb_client = APIClient()
        self.gb_client.force_authenticate(user=self.gb_owner)
        self.pk_client = APIClient()
        self.pk_client.force_authenticate(user=self.pk_owner)
        self.sa_client = APIClient()
        self.sa_client.force_authenticate(user=self.superadmin)

    def test_uk_us_vs_pk_feature_flags_and_403_enforcement(self):
        from django.conf import settings
        self.assertEqual(settings.BILLING_GRACE_DAYS, 3)

        # US & GB get all 4 flags True via /api/accounts/me/
        us_me = self.us_client.get("/api/accounts/me/").json()
        self.assertEqual(us_me["country"], "US")
        self.assertEqual(us_me["country_display"], "United States")
        self.assertTrue(us_me["feature_flags"]["integrations_sheets_webhooks"])
        self.assertTrue(us_me["feature_flags"]["zero_wait_dispatch"])
        self.assertTrue(us_me["feature_flags"]["modular_addons"])
        self.assertTrue(us_me["feature_flags"]["developer_api_keys"])

        gb_me = self.gb_client.get("/api/accounts/me/").json()
        self.assertEqual(gb_me["country"], "GB")
        self.assertEqual(gb_me["country_display"], "United Kingdom")
        self.assertTrue(gb_me["feature_flags"]["integrations_sheets_webhooks"])

        # PK gets all 4 flags False by default
        pk_me = self.pk_client.get("/api/accounts/me/").json()
        self.assertEqual(pk_me["country"], "PK")
        self.assertEqual(pk_me["country_display"], "Pakistan")
        self.assertFalse(pk_me["feature_flags"]["integrations_sheets_webhooks"])
        self.assertFalse(pk_me["feature_flags"]["zero_wait_dispatch"])
        self.assertFalse(pk_me["feature_flags"]["modular_addons"])
        self.assertFalse(pk_me["feature_flags"]["developer_api_keys"])

        # US & GB owners can access integrations (200), PK owner receives clean 403
        self.assertEqual(self.us_client.get("/api/operations/integrations/sheets/").status_code, 200)
        self.assertEqual(self.gb_client.get("/api/operations/integrations/webhooks/").status_code, 200)
        pk_resp = self.pk_client.get("/api/operations/integrations/sheets/")
        self.assertEqual(pk_resp.status_code, 403)
        self.assertEqual(pk_resp.json()["code"], "feature_not_enabled")

    def test_superadmin_feature_override_unlocks_pk_integrations(self):
        from operations.models import PlatformAuditLog

        # Override integrations_sheets_webhooks=True on PK company
        res = self.sa_client.patch(
            f"/api/superadmin/companies/{self.pk_co.id}/features/",
            {"feature_overrides": {"integrations_sheets_webhooks": True}},
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.json()["feature_flags"]["integrations_sheets_webhooks"])
        self.assertFalse(res.json()["feature_flags"]["zero_wait_dispatch"])
        self.assertTrue(
            PlatformAuditLog.objects.filter(
                target_company=self.pk_co,
                action="company_region_features_updated",
            ).exists()
        )

        # PK owner now has access (200) & fresh User object reflects override in /me
        self.assertEqual(self.pk_client.get("/api/operations/integrations/sheets/").status_code, 200)
        self.pk_owner.refresh_from_db()
        self.assertTrue(self.pk_client.get("/api/accounts/me/").json()["feature_flags"]["integrations_sheets_webhooks"])

        # Removing override (null) restores PK default (False -> 403)
        res_reset = self.sa_client.patch(
            f"/api/superadmin/companies/{self.pk_co.id}/features/",
            {"feature_overrides": {"integrations_sheets_webhooks": None}},
            format="json",
        )
        self.assertEqual(res_reset.status_code, 200)
        self.assertFalse(res_reset.json()["feature_flags"]["integrations_sheets_webhooks"])
        self.assertEqual(self.pk_client.get("/api/operations/integrations/sheets/").status_code, 403)

    def test_public_pricing_config_for_us_gb_pk(self):
        anon = APIClient()

        us_cfg = anon.get("/api/billing/pricing-config/?country=US").json()
        self.assertEqual(us_cfg["pricing_model"], "fixed")
        self.assertEqual(us_cfg["billing_currency"], "USD")
        self.assertEqual(us_cfg["display_currency"]["symbol"], "$")
        self.assertEqual(us_cfg["plans"][0]["usd_price"], 90.86)
        self.assertEqual(us_cfg["plans"][0]["display_price_formatted"], "$90.86")
        us_feats = us_cfg["plans"][0]["included_features"]
        self.assertIn("AI Voice & Chat Agent", us_feats)
        self.assertIn("Google Sheets Live Auto-Sync", us_feats)
        self.assertIn("Multi-Department POS/ERP Webhooks", us_feats)
        self.assertTrue(any("Assisted Custom Software Integration" in f for f in us_feats))

        gb_cfg = anon.get("/api/billing/pricing-config/?country=GB").json()
        self.assertEqual(gb_cfg["billing_currency"], "USD")
        self.assertEqual(gb_cfg["display_currency"]["code"], "GBP")
        self.assertEqual(gb_cfg["display_currency"]["symbol"], "£")
        self.assertEqual(gb_cfg["plans"][0]["usd_price"], 90.86)
        self.assertEqual(gb_cfg["plans"][0]["display_price_formatted"], "£71.78")
        gb_feats = gb_cfg["plans"][0]["included_features"]
        self.assertIn("Google Sheets Live Auto-Sync", gb_feats)
        self.assertIn("Multi-Department POS/ERP Webhooks", gb_feats)
        self.assertTrue(any("Assisted Custom Software Integration" in f for f in gb_feats))

        pk_cfg = anon.get("/api/billing/pricing-config/?country=PK").json()
        self.assertEqual(pk_cfg["billing_currency"], "USD")
        self.assertEqual(pk_cfg["display_currency"]["code"], "PKR")
        self.assertEqual(pk_cfg["display_currency"]["symbol"], "Rs.")
        self.assertEqual(pk_cfg["plans"][0]["usd_price"], 35.0)
        self.assertEqual(pk_cfg["plans"][0]["display_price_formatted"], "Rs. 9,730")
        self.assertIn("billed in USD", pk_cfg["billing_note"])
        pk_feats = pk_cfg["plans"][0]["included_features"]
        self.assertIn("AI Voice & Chat Agent", pk_feats)
        self.assertIn("3-day billing grace period", pk_feats)
        pk_joined = " | ".join(pk_feats)
        self.assertNotIn("Google Sheets", pk_joined)
        self.assertNotIn("Webhook", pk_joined)
        self.assertNotIn("Custom Software", pk_joined)

    @patch("operations.integrations_service.requests.post")
    def test_superadmin_assisted_integration_setup_for_other_company(self, mock_post):
        mock_post.return_value = MagicMock(status_code=200, text='{"ok":true}')

        # SuperAdmin can create & test Google Sheet on behalf of PK company via company_id
        sh_create = self.sa_client.post(
            f"/api/operations/integrations/sheets/?company_id={self.pk_co.id}",
            {
                "name": "Assisted PK Sheet",
                "webhook_url": "https://script.google.com/macros/s/pk-assisted/exec",
            },
            format="json",
        )
        self.assertEqual(sh_create.status_code, 201)
        sh_id = sh_create.json()["id"]
        self.assertEqual(sh_create.json()["company_id"], self.pk_co.id)

        sh_test = self.sa_client.post(f"/api/operations/integrations/sheets/{sh_id}/test/?company_id={self.pk_co.id}")
        self.assertEqual(sh_test.status_code, 200)
        self.assertEqual(sh_test.json()["log"]["status"], "success")
        self.assertEqual(sh_test.json()["log"]["company_id"], self.pk_co.id)

        # US owner CANNOT access PK company's assisted resources even by passing ?company_id=
        us_impersonate = self.us_client.get(f"/api/operations/integrations/sheets/?company_id={self.pk_co.id}")
        self.assertEqual(us_impersonate.status_code, 200)
        self.assertEqual(us_impersonate.json()["results"], [])
        self.assertEqual(
            self.us_client.delete(f"/api/operations/integrations/sheets/{sh_id}/?company_id={self.pk_co.id}").status_code,
            404,
        )

        # SuperAdmin can list PK logs and create/test a Webhook for PK company
        wh_create = self.sa_client.post(
            "/api/operations/integrations/webhooks/",
            {
                "company_id": self.pk_co.id,
                "name": "Assisted PK Webhook",
                "department": "restaurant",
                "target_url": "https://erp.lahorespice.pk/hooks/rides",
            },
            format="json",
        )
        self.assertEqual(wh_create.status_code, 201)
        wh_test = self.sa_client.post(f"/api/operations/integrations/webhooks/{wh_create.json()['id']}/test/")
        self.assertEqual(wh_test.status_code, 200)
        self.assertEqual(wh_test.json()["log"]["company_id"], self.pk_co.id)

        logs_res = self.sa_client.get(f"/api/operations/integrations/logs/?company_id={self.pk_co.id}")
        self.assertEqual(logs_res.status_code, 200)
        self.assertEqual(logs_res.json()["count"], 2)
