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
